def get_all_crops(db):

    crops = db.execute("""
        SELECT *
        FROM crops
        ORDER BY crop_name ASC
    """).fetchall()

    return crops


def search_crops(db, search_term="", crop_type="All"):

    query = """
        SELECT *
        FROM crops
        WHERE 1 = 1
    """

    parameters = []

    if search_term:

        query += """
            AND crop_name LIKE ?
        """

        parameters.append(f"%{search_term}%")

    if crop_type != "All":

        query += """
            AND crop_type = ?
        """

        parameters.append(crop_type)

    query += """
        ORDER BY crop_name ASC
    """

    crops = db.execute(
        query,
        parameters
    ).fetchall()

    return crops


def get_crop_details(db, crop_id):

    crop = db.execute("""
        SELECT *
        FROM crops
        WHERE id = ?
    """, (crop_id,)).fetchone()

    return crop