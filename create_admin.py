from app import app, db, User
import bcrypt

with app.app_context():
    email = "admin@mre.ai"
    password = "admin123"
    
    # Vérifier si l'admin existe déjà
    existing = User.query.filter_by(email=email).first()
    if existing:
        print(f"✅ L'administrateur {email} existe déjà.")
    else:
        # Créer un nouvel administrateur
        hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        admin = User(
            email=email,
            password=hashed,
            country="Maroc",
            sector_interest="real_estate"
        )
        db.session.add(admin)
        db.session.commit()
        print(f"✅ Administrateur créé avec succès !")
        print(f"   Email : {email}")
        print(f"   Mot de passe : {password}")
        print(f"⚠️  Changez ce mot de passe après la première connexion.")
    
    # Afficher tous les administrateurs
    print("\n📋 Liste des administrateurs :")
    admins = User.query.all()
    if admins:
        for a in admins:
            print(f"   - {a.email} (depuis {a.created_at.strftime('%d/%m/%Y')})")
    else:
        print("   Aucun administrateur trouvé.")