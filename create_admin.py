from app import app, db, User
import bcrypt

with app.app_context():
    email = "admin@mre.ai"
    password = "admin123"
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    if not User.query.filter_by(email=email).first():
        db.session.add(User(email=email, password=hashed, country="Maroc", sector_interest="real_estate"))
        db.session.commit()
        print("Admin cree :", email, "/", password)
    else:
        print("Admin existe deja.")