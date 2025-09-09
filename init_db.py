#!/usr/bin/env python3
"""
Database initialization script for Railway deployment
Creates tables and default admin user
"""

import os
import sys
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from passlib.context import CryptContext
from datetime import datetime

# Add the current directory to Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# Import from main.py
from main import Base, User, engine, SessionLocal

def init_database():
    """Initialize database with tables and default admin user"""
    
    print("🔧 Initializing database...")
    
    # Create all tables
    print("📋 Creating database tables...")
    Base.metadata.create_all(bind=engine)
    print("✅ Tables created successfully!")
    
    # Create session
    db = SessionLocal()
    
    try:
        # Check if admin user already exists
        existing_admin = db.query(User).filter(User.username == "admin").first()
        
        if existing_admin:
            print("👤 Admin user already exists!")
            return
        
        # Create password context
        pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
        
        # Create default admin user
        print("👤 Creating default admin user...")
        admin_user = User(
            username="admin",
            email="admin@inventory.com",
            full_name="System Administrator",
            hashed_password=pwd_context.hash("admin123"),
            is_active=True,
            is_admin=True,
            created_at=datetime.utcnow()
        )
        
        db.add(admin_user)
        db.commit()
        
        print("✅ Default admin user created successfully!")
        print("📝 Login credentials:")
        print("   Username: admin")
        print("   Password: admin123")
        
    except Exception as e:
        print(f"❌ Error creating admin user: {e}")
        db.rollback()
        raise
    finally:
        db.close()

def test_connection():
    """Test database connection"""
    try:
        print("🔍 Testing database connection...")
        
        # Test basic connection
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 1"))
            print("✅ Database connection successful!")
            
        # Test user query
        db = SessionLocal()
        try:
            user_count = db.query(User).count()
            print(f"📊 Total users in database: {user_count}")
        finally:
            db.close()
            
    except Exception as e:
        print(f"❌ Database connection failed: {e}")
        raise

if __name__ == "__main__":
    print("🚀 Starting database initialization...")
    print(f"📍 Database URL: {os.getenv('DATABASE_URL', 'SQLite (local)')}")
    
    try:
        test_connection()
        init_database()
        print("🎉 Database initialization completed successfully!")
        
    except Exception as e:
        print(f"💥 Database initialization failed: {e}")
        sys.exit(1)
