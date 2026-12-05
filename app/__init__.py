import os
import secrets

from flask import (
    Flask, render_template, request,
    redirect, url_for, flash, session
)

from app.database import init_db, get_db
from app.services.crop_advisor import recommend_crops
from app.services.crop_explorer import (
    get_all_crops,
    search_crops,
    get_crop_details
)
from app.services.crop_budget import calculate_crop_budget
from app.services.investment_calculator import calculate_investment
from app.services.weather_service import get_weather

from app.services.market_intelligence import (
    add_market_report,
    get_market_reports,
    get_market_dashboard,
    analyse_market_report
)
from app.services.buyer_matching import (
    add_buyer,
    get_buyers,
    match_buyers,
    add_produce_listing,
    get_produce_listings,
    match_listing_to_buyers
)

from app.services.buyer_discovery import (
    CROPS as DISCOVERY_CROPS,
    discover_buyer_leads,
    get_buyer_discovery_leads,
)

from app.services.export_readiness import (
    calculate_export_readiness,
    save_export_assessment,
    get_export_assessments
)
from app.services.caimex_service import get_caimex_response
from app.services.crop__health import (
    save_crop_health_report,
    get_crop_health_reports,
    detect_crop_outbreaks
)


def create_app():

    app = Flask(__name__)

    app.config["SECRET_KEY"] = os.getenv("FLASK_SECRET_KEY") or secrets.token_hex(32)
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    init_db(app)
   
 # DASHBOARD

    @app.route("/")
    def home():

        db = get_db()

        total_farmers = db.execute("""
            SELECT COUNT(*) AS total
            FROM farmers
        """).fetchone()["total"]

        total_health_reports = db.execute("""
            SELECT COUNT(*) AS total
            FROM crop_health_reports
        """).fetchone()["total"]

        outbreak_alerts = detect_crop_outbreaks(db)

        dashboard_stats = {
            "total_farmers": total_farmers,
            "total_health_reports": total_health_reports,
            "total_outbreaks": len(outbreak_alerts)
        }

        return render_template(
            "index.html",
            dashboard_stats=dashboard_stats,
            outbreak_alerts=outbreak_alerts
        )
        # FARMER REGISTRATION

    @app.route("/farmers/register", methods=["GET", "POST"])
    def register_farmer():

        if request.method == "POST":

            full_name = request.form["full_name"].strip()
            phone = request.form["phone"].strip()
            location = request.form["location"].strip()

            try:
                farm_size = float(request.form["farm_size"])
                experience = int(request.form["experience"])

                if farm_size <= 0 or experience < 0:
                    raise ValueError

            except ValueError:
                flash("Enter a valid farm size and experience.")
                return redirect(url_for("register_farmer"))

            if not full_name or not phone or not location:
                flash("Please complete all required fields.")
                return redirect(url_for("register_farmer"))

            db = get_db()

            db.execute("""
                INSERT INTO farmers
                (full_name, phone, location, farm_size, experience)
                VALUES (?, ?, ?, ?, ?)
            """, (full_name, phone, location, farm_size, experience))

            db.commit()

            flash("Farmer registered successfully!")

            return redirect(url_for("farmers"))

        return render_template("register_farmer.html")

    # FARMER DIRECTORY

    @app.route("/farmers")
    def farmers():

        db = get_db()

        all_farmers = db.execute(
            "SELECT * FROM farmers ORDER BY id DESC"
        ).fetchall()

        return render_template(
            "farmers.html",
            farmers=all_farmers
        )

        # FARMER PRODUCE MARKETPLACE

    @app.route("/marketplace", methods=["GET", "POST"])
    def marketplace():

        db = get_db()

        if request.method == "POST":

            try:
                farmer_id = int(request.form.get("farmer_id"))
                crop_name = request.form.get("crop_name", "")
                quantity = request.form.get("quantity_available", "")
                unit = request.form.get("unit", "")
                expected_price = request.form.get("expected_price", "")
                currency = request.form.get("currency", "USD")
                availability_date = request.form.get("availability_date", "")
                quality_grade = request.form.get("quality_grade", "")

                add_produce_listing(
                    db=db,
                    farmer_id=farmer_id,
                    crop_name=crop_name,
                    quantity_available=quantity,
                    unit=unit,
                    expected_price=expected_price,
                    currency=currency,
                    availability_date=availability_date,
                    quality_grade=quality_grade
                )

                flash("Produce successfully listed on the marketplace!")

                return redirect(url_for("marketplace"))

            except (ValueError, TypeError):
                flash("Unable to list produce. Check the information entered.")

        registered_farmers = db.execute("""
            SELECT id, full_name, location
            FROM farmers
            ORDER BY full_name ASC
        """).fetchall()

        available_crops = db.execute("""
            SELECT crop_name
            FROM crops
            ORDER BY crop_name ASC
        """).fetchall()

        listings = get_produce_listings(db)

        return render_template(
            "marketplace.html",
            farmers=registered_farmers,
            crops=available_crops,
            listings=listings
        )

    
    # MATCH FARM PRODUCE WITH POTENTIAL BUYERS

    @app.route("/marketplace/<int:listing_id>/matches")
    def marketplace_matches(listing_id):

        db = get_db()

        listing = db.execute("""
            SELECT
                produce_listings.*,
                farmers.full_name,
                farmers.location,
                farmers.phone
            FROM produce_listings
            JOIN farmers
                ON produce_listings.farmer_id = farmers.id
            WHERE produce_listings.id = ?
        """, (listing_id,)).fetchone()

        if listing is None:
            flash("Produce listing not found.")
            return redirect(url_for("marketplace"))

        matched_buyers = match_listing_to_buyers(
            db,
            listing_id
        )

        return render_template(
            "marketplace_matches.html",
            listing=listing,
            matched_buyers=matched_buyers
        )

    # CROP ADVISOR

    @app.route("/crop-advisor", methods=["GET", "POST"])
    def crop_advisor():

        recommendations = None

        if request.method == "POST":

            region = request.form.get("region")
            water = request.form.get("water")
            soil = request.form.get("soil")

            valid_regions = ["II", "III", "IV", "V"]

            valid_water = [
                "Reliable",
                "Limited",
                "Rainfed"
            ]

            valid_soils = [
                "Sandy",
                "Sandy loam",
                "Loam",
                "Clay loam",
                "Clay"
            ]

            if (
                region not in valid_regions
                or water not in valid_water
                or soil not in valid_soils
            ):
                flash("Please select valid farming conditions.")
                return redirect(url_for("crop_advisor"))

            db = get_db()

            recommendations = recommend_crops(
                db,
                region,
                water,
                soil
            )

        return render_template(
            "crop_advisor.html",
            recommendations=recommendations
        )
    # CROP EXPLORER

    @app.route("/crop-explorer")
    def crop_explorer():

        db = get_db()

        search_term = request.args.get("search", "").strip()
        crop_type = request.args.get("type", "All")
       
        valid_types = ["All"] + [
            row["crop_type"]
            for row in db.execute("""
                SELECT DISTINCT crop_type
                FROM crops
                ORDER BY crop_type
            """).fetchall()
        ]
        
        if crop_type not in valid_types:
            crop_type = "All"

        crops = search_crops(
            db,
            search_term,
            crop_type
        )

        return render_template(
            "crop_explorer.html",
            crops=crops,
            search_term=search_term,
            selected_type=crop_type,
            crop_types=valid_types
        )


    # CROP DETAILS

    @app.route("/crop-explorer/<int:crop_id>")
    def crop_details(crop_id):

        db = get_db()


        crop = get_crop_details(db, crop_id)

        if crop is None:
            flash("The selected crop could not be found.")
            return redirect(url_for("crop_explorer"))

        return render_template(
            "crop_details.html",
            crop=crop
        )
    # INVESTMENT CALCULATOR

    @app.route("/investment-calculator", methods=["GET", "POST"])
    def investment_calculator():

        results = None

        prefill = session.get("crop_budget_transfer", {})

        if request.method == "POST":

            try:
                land_size = float(request.form.get("land_size"))
                seed_cost = float(request.form.get("seed_cost"))
                fertiliser_cost = float(request.form.get("fertiliser_cost"))
                chemical_cost = float(request.form.get("chemical_cost"))
                labour_cost = float(request.form.get("labour_cost"))

                land_preparation_cost = float(
                    request.form.get("land_preparation_cost")
                )

                other_costs = float(request.form.get("other_costs"))

                expected_yield = float(
                    request.form.get("expected_yield")
                )

                selling_price = float(
                    request.form.get("selling_price")
                )

                results = calculate_investment(
                    land_size=land_size,
                    seed_cost=seed_cost,
                    fertiliser_cost=fertiliser_cost,
                    chemical_cost=chemical_cost,
                    labour_cost=labour_cost,
                    land_preparation_cost=land_preparation_cost,
                    other_costs=other_costs,
                    expected_yield_per_hectare=expected_yield,
                    selling_price_per_tonne=selling_price
                )

            except (ValueError, TypeError):
                flash(
                    "Please enter valid numbers. Costs, yield and price "
                    "cannot be negative, and land size must be greater than zero."
                )

        return render_template(
            "investment_calculator.html",
            results=results,
            prefill=prefill
        )

       # CROP BUDGET PLANNER

    @app.route("/crop-budget", methods=["GET", "POST"])
    def crop_budget():

        budget = None

        crop_name = request.args.get("crop_name", "")

        land_size = ""

        submitted_prices = {}

        if request.method == "POST":

            crop_name = request.form.get(
                "crop_name", ""
            ).strip()

            land_size = request.form.get(
                "land_size", ""
            ).strip()

            # Clear any previous budget transfer.

            session.pop("crop_budget_transfer", None)

            try:

                import math

                land_size = float(land_size)

                if not math.isfinite(land_size) or land_size <= 0:
                    raise ValueError

                db = get_db()

                # VALIDATE THE SELECTED CROP

                crop = db.execute("""
                    SELECT crop_name
                    FROM crops
                    WHERE crop_name = ?
                """, (crop_name,)).fetchone()

                if crop is None:

                    flash("Please select a valid crop.")

                else:

                    # GENERATE AUTOMATIC CROP BUDGET

                    budget = calculate_crop_budget(
                        db,
                        crop_name,
                        land_size
                    )

                    if budget is None:

                        flash(
                            "Input requirements for this crop "
                            "have not yet been added."
                        )

                    elif budget["prices_complete"]:

                        # ORGANISE INPUT COSTS

                        costs = {
                            "seed_cost": 0,
                            "fertiliser_cost": 0,
                            "chemical_cost": 0,
                            "other_costs": 0
                        }

                        for item in budget["budget_items"]:

                            name = item["input_name"].lower()

                            cost = item["estimated_cost"] or 0

                            if "seed" in name:

                                costs["seed_cost"] += cost

                            elif (
                                "fertiliser" in name
                                or "fertilizer" in name
                            ):

                                costs["fertiliser_cost"] += cost

                            elif any(word in name for word in [
                                "chemical",
                                "pesticide",
                                "herbicide",
                                "fungicide"
                            ]):

                                costs["chemical_cost"] += cost

                            else:

                                costs["other_costs"] += cost

                        # TRANSFER BUDGET TO INVESTMENT CALCULATOR

                        session["crop_budget_transfer"] = {

                            "crop_name": crop_name,

                            "land_size": land_size,

                            **costs

                        }

                    else:

                        flash(
                            "Your budget has been generated, "
                            "but verified supplier prices are "
                            "unavailable for some inputs. "
                            "The investment calculator will "
                            "remain unavailable until all "
                            "required prices are available."
                        )

            except (ValueError, TypeError):

                flash(
                    "Please enter a valid farm size greater than zero."
                )

        # RETRIEVE AVAILABLE CROPS

        db = get_db()

        crops = db.execute("""
            SELECT crop_name
            FROM crops
            ORDER BY crop_name
        """).fetchall()

        return render_template(
            "crop_budget.html",

            budget=budget,

            crop_name=crop_name,

            land_size=land_size,

            crops=crops,

            submitted_prices=submitted_prices
        )

    # WEATHER INTELLIGENCE

    @app.route("/weather", methods=["GET", "POST"])
    def weather():

        weather_data = None
        error = None
        location = ""

        if request.method == "POST":

            location = request.form.get("location", "").strip()

            result = get_weather(location)

            if result["success"]:
                weather_data = result
            else:
                error = result.get(
                    "error",
                    "Unable to retrieve weather."
                )

        return render_template(
            "weather.html",
            weather_data=weather_data,
            error=error,
            location=location
        )

    # GLOBAL MARKET INTELLIGENCE

    @app.route("/market-intelligence", methods=["GET", "POST"])
    def market_intelligence():

        db = get_db()

        if request.method == "POST":

            try:

                crop_name = request.form.get(
                    "crop_name", ""
                )

                market = request.form.get(
                    "market", ""
                )

                demand_level = request.form.get(
                    "demand_level", ""
                )

                supply_level = request.form.get(
                    "supply_level", ""
                )

                price_text = request.form.get(
                    "price", ""
                ).strip()

                price = float(price_text) if price_text else None

                currency = request.form.get(
                    "currency", ""
                )

                opportunity = request.form.get(
                    "opportunity", ""
                )

                risk = request.form.get(
                    "risk", ""
                )

                source = request.form.get(
                    "source", ""
                )

                add_market_report(
                    db=db,
                    crop_name=crop_name,
                    market=market,
                    demand_level=demand_level,
                    supply_level=supply_level,
                    price=price,
                    currency=currency,
                    opportunity=opportunity,
                    risk=risk,
                    source=source
                )

                flash("Market report saved successfully!")

                return redirect(url_for("market_intelligence"))

            except (ValueError, TypeError):
                flash(
                    "Unable to save the report. "
                    "Check the information you entered."
                )

        dashboard = get_market_dashboard(db)

        reports = dashboard["reports"]

        analysed_reports = []

        for report in reports:

            analysis = analyse_market_report(report)

            analysed_reports.append({
                "report": report,
                "analysis": analysis
            })

        return render_template(
            "market_intelligence.html",
            dashboard=dashboard,
            reports=analysed_reports
        )
           # INTERNATIONAL BUYER MATCHING

    @app.route("/buyers", methods=["GET", "POST"])
    def buyer_matching():

        db = get_db()

        if request.method == "POST":

            try:
                add_buyer(
                    db=db,
                    buyer_name=request.form.get("buyer_name", ""),
                    country=request.form.get("country", ""),
                    organisation_type=request.form.get("organisation_type", ""),
                    location=request.form.get("location", ""),

                    crop_required=request.form.get("crop_required", ""),
                    quantity_required=request.form.get("quantity_required", ""),
                    unit=request.form.get("unit", ""),
                    crops_handled=request.form.get("crops_handled", ""),

                    contact_details=request.form.get("contact_details", ""),
                    website=request.form.get("website", ""),
                    email=request.form.get("email", ""),
                    phone=request.form.get("phone", ""),

                    source=request.form.get("source", ""),
                    source_url=request.form.get("source_url", ""),

                    procurement_status=request.form.get(
                        "procurement_status", "Unconfirmed"
                    ),

                    verification_notes=request.form.get(
                        "verification_notes", ""
                    ),

                    verified=False
                )

                flash(
                    "Potential buyer organisation registered successfully!"
                )

                return redirect(url_for("buyer_matching"))

            except (ValueError, TypeError):
                flash(
                    "Unable to add buyer. Check the information entered."
                )

        crop_name = request.args.get("crop_name", "").strip()

        buyers = get_buyers(db)

        matched_buyers = []

        if crop_name:
            matched_buyers = match_buyers(db, crop_name)

        return render_template(
            "buyers.html",
            buyers=buyers,
            matched_buyers=matched_buyers,
            crop_name=crop_name
        )
          # AUTOMATED BUYER DISCOVERY

    @app.route("/buyer-discovery", methods=["GET", "POST"])
    def buyer_discovery():

        db = get_db()
        scan_result = None

        if request.method == "POST":

            selected_crop = request.form.get("crop", "All")

            selected_crops = (
                DISCOVERY_CROPS
                if selected_crop == "All"
                else [selected_crop]
            )

            scan_result = discover_buyer_leads(
                db,
                crops=selected_crops
            )

            if scan_result["errors"] and not scan_result["new_leads"]:

                flash(
                    "Discovery failed. Check your internet connection."
                )

            else:

                flash(
                    f"Discovery complete: "
                    f"{scan_result['new_leads']} new leads found."
                )

        leads = get_buyer_discovery_leads(db)

        return render_template(
            "buyer_discovery.html",
            leads=leads,
            crops=DISCOVERY_CROPS,
            scan_result=scan_result
        )
        # EXPORT READINESS

    @app.route("/export-readiness", methods=["GET", "POST"])
    def export_readiness():

        db = get_db()

        assessment = None
        crop_name = ""

        if request.method == "POST":

            try:

                crop_name = request.form.get(
                    "crop_name", ""
                ).strip()

                production_quantity = request.form.get(
                    "production_quantity", ""
                )

                quality_confirmed = (
                    request.form.get("quality_confirmed") == "on"
                )

                documentation_ready = (
                    request.form.get("documentation_ready") == "on"
                )

                certification_ready = (
                    request.form.get("certification_ready") == "on"
                )

                packaging_ready = (
                    request.form.get("packaging_ready") == "on"
                )

                transport_ready = (
                    request.form.get("transport_ready") == "on"
                )

                if not crop_name:
                    raise ValueError("Please select a crop.")

                assessment = calculate_export_readiness(
                    production_quantity=production_quantity,
                    quality_confirmed=quality_confirmed,
                    documentation_ready=documentation_ready,
                    certification_ready=certification_ready,
                    packaging_ready=packaging_ready,
                    transport_ready=transport_ready
                )

                save_export_assessment(
                    db,
                    crop_name,
                    assessment
                )

                flash("Export assessment completed and saved!")

            except (ValueError, TypeError):
                flash(
                    "Unable to complete assessment. "
                    "Check the crop and production quantity."
                )

        assessments = get_export_assessments(db)

        return render_template(
            "export_readiness.html",
            assessment=assessment,
            assessments=assessments,
            crop_name=crop_name
        )
       
            # CROP HEALTH WATCH

    @app.route("/crop-health", methods=["GET", "POST"])
    def crop_health():

        db = get_db()

        if request.method == "POST":

            try:
                farmer_id = int(request.form.get("farmer_id"))
                crop_name = request.form.get("crop_name", "").strip()
                location = request.form.get("location", "").strip()
                symptoms = request.form.get("symptoms", "").strip()
                severity = request.form.get("severity", "")

                farmer = db.execute(
                    "SELECT id FROM farmers WHERE id = ?",
                    (farmer_id,)
                ).fetchone()

                if farmer is None:
                    raise ValueError("Please select a registered farmer.")

                save_crop_health_report(
                    db,
                    farmer_id,
                    crop_name,
                    location,
                    symptoms,
                    severity
                )

                flash(
                    "Crop health report submitted successfully.",
                    "success"
                )

                return redirect(url_for("crop_health"))

            except (ValueError, TypeError) as error:
                flash(str(error), "danger")

        farmers = db.execute("""
            SELECT id, full_name
            FROM farmers
            ORDER BY full_name
        """).fetchall()

        reports = get_crop_health_reports(db)

        outbreak_alerts = detect_crop_outbreaks(db)

        return render_template(
            "crop_health.html",
            farmers=farmers,
            reports=reports,
            outbreak_alerts=outbreak_alerts
        )
               # CAIMEX AI ASSISTANT

    @app.route("/caimex", methods=["GET", "POST"])
    def caimex():

        db = get_db()

        response = None
        source = None
        question = ""

        if request.method == "POST":

            question = request.form.get(
                "question", ""
            )

            result = get_caimex_response(
                db,
                question
            )

            response = result["response"]
            source = result["source"]

        return render_template(
            "caimex.html",
            response=response,
            source=source,
            question=question
        )

    return app