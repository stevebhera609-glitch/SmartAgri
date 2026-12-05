"""Development entry point for SmartAgri."""
import os
from app import create_app

app = create_app()

if __name__ == "__main__":
    debug_mode = os.getenv("SMARTAGRI_DEBUG", "false").strip().lower() in {"1", "true", "yes"}
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")), debug=debug_mode)
