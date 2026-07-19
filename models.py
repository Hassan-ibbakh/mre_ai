from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime

db = SQLAlchemy()

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Profil MRE
    country = db.Column(db.String(100))           # pays de résidence
    sector_interest = db.Column(db.String(50))    # 'real_estate', 'agriculture', etc.
    budget_min = db.Column(db.Integer)
    budget_max = db.Column(db.Integer)
    is_mre = db.Column(db.Boolean, default=True)

    # Relation avec l'historique des conversations (optionnel)
    # conversations = db.relationship('Conversation', backref='user', lazy=True)