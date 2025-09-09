from fastapi import FastAPI, Depends, HTTPException, Request, Form, status, File, UploadFile, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, DateTime, ForeignKey, func, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session, relationship
from sqlalchemy.exc import IntegrityError
from passlib.context import CryptContext
from jose import JWTError, jwt
from datetime import datetime, timedelta
from typing import Optional
import os
import json
import zipfile
import tempfile
import shutil
import uvicorn
from io import BytesIO

# Database setup
import os
DATABASE_URL = os.getenv("DATABASE_URL")
if DATABASE_URL:
    # Railway PostgreSQL
    SQLALCHEMY_DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
    engine = create_engine(SQLALCHEMY_DATABASE_URL)
else:
    # Local SQLite
    SQLALCHEMY_DATABASE_URL = "sqlite:///./inventory.db"
    engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Security
SECRET_KEY = os.getenv("SECRET_KEY", "your-secret-key-here-change-in-production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# FastAPI app
app = FastAPI(title="نظام إدارة المخزون", description="Simple Inventory Management System")

# Initialize database on startup
@app.on_event("startup")
async def startup_event():
    """Initialize database tables on startup"""
    try:
        # Create all tables
        Base.metadata.create_all(bind=engine)
        
        # Create default admin user if not exists
        db = SessionLocal()
        try:
            existing_admin = db.query(User).filter(User.username == "admin").first()
            if not existing_admin:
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
                print("✅ Default admin user created!")
        finally:
            db.close()
    except Exception as e:
        print(f"❌ Database initialization error: {e}")

# Static files and templates
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# Database Models
class User(Base):
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    full_name = Column(String)
    email = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    role = Column(String, default="storekeeper")  # admin, storekeeper, accountant
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Supplier(Base):
    __tablename__ = "suppliers"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    contact_person = Column(String)
    phone = Column(String)
    address = Column(Text)
    email = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)

class Product(Base):
    __tablename__ = "products"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    code = Column(String, unique=True, index=True)
    unit = Column(String)  # kg, piece, liter, etc.
    min_quantity = Column(Float, default=0)
    current_stock = Column(Float, default=0)
    unit_cost = Column(Float, default=0)
    description = Column(Text)
    is_manufactured = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class PurchaseInvoice(Base):
    __tablename__ = "purchase_invoices"
    
    id = Column(Integer, primary_key=True, index=True)
    invoice_number = Column(String, unique=True, index=True)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"))
    total_amount = Column(Float, default=0)
    invoice_date = Column(DateTime, default=datetime.utcnow)
    is_posted = Column(Boolean, default=False)
    notes = Column(Text)
    
    supplier = relationship("Supplier")
    items = relationship("PurchaseInvoiceItem", back_populates="invoice")

class PurchaseInvoiceItem(Base):
    __tablename__ = "purchase_invoice_items"
    
    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(Integer, ForeignKey("purchase_invoices.id"))
    product_id = Column(Integer, ForeignKey("products.id"))
    quantity = Column(Float)
    unit_price = Column(Float)
    total_price = Column(Float)
    
    invoice = relationship("PurchaseInvoice", back_populates="items")
    product = relationship("Product")

class IssueSlip(Base):
    __tablename__ = "issue_slips"
    
    id = Column(Integer, primary_key=True, index=True)
    slip_number = Column(String, unique=True, index=True)
    issue_date = Column(DateTime, default=datetime.utcnow)
    is_posted = Column(Boolean, default=False)
    notes = Column(Text)
    issued_by = Column(String)
    
    items = relationship("IssueSlipItem", back_populates="slip")

class IssueSlipItem(Base):
    __tablename__ = "issue_slip_items"
    
    id = Column(Integer, primary_key=True, index=True)
    slip_id = Column(Integer, ForeignKey("issue_slips.id"))
    product_id = Column(Integer, ForeignKey("products.id"))
    quantity = Column(Float)
    unit_cost = Column(Float)
    
    slip = relationship("IssueSlip", back_populates="items")
    product = relationship("Product")

class BillOfMaterials(Base):
    __tablename__ = "bill_of_materials"
    
    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"))
    raw_material_id = Column(Integer, ForeignKey("products.id"))
    quantity_required = Column(Float)
    
    product = relationship("Product", foreign_keys=[product_id])
    raw_material = relationship("Product", foreign_keys=[raw_material_id])

class PriceHistory(Base):
    __tablename__ = "price_history"
    
    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"))
    old_price = Column(Float)
    new_price = Column(Float)
    change_date = Column(DateTime, default=datetime.utcnow)
    change_reason = Column(String(255))  # "purchase", "manual_update", etc.
    user_id = Column(Integer, ForeignKey("users.id"))
    
    product = relationship("Product")
    user = relationship("User")

class ProductionOrder(Base):
    __tablename__ = "production_orders"
    
    id = Column(Integer, primary_key=True, index=True)
    order_number = Column(String, unique=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"))
    quantity_to_produce = Column(Float)
    production_date = Column(DateTime, default=datetime.utcnow)
    is_posted = Column(Boolean, default=False)
    total_cost = Column(Float, default=0)
    notes = Column(Text)
    
    product = relationship("Product")

class StockMovement(Base):
    __tablename__ = "stock_movements"
    
    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"))
    movement_type = Column(String)  # purchase, issue, production
    quantity = Column(Float)
    unit_cost = Column(Float)
    reference_id = Column(Integer)  # ID of the source transaction
    reference_type = Column(String)  # purchase_invoice, issue_slip, production_order
    movement_date = Column(DateTime, default=datetime.utcnow)
    
    product = relationship("Product")

# Create tables
Base.metadata.create_all(bind=engine)

# Database dependency
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# Authentication functions
def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def get_current_user(request: Request, db: Session = Depends(get_db)):
    token = request.cookies.get("access_token")
    if not token:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            return None
    except JWTError:
        return None
    
    user = db.query(User).filter(User.username == username).first()
    return user

def require_auth(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    if not user:
        raise HTTPException(status_code=302, headers={"Location": "/login"})
    return user

def require_role(allowed_roles: list):
    def role_checker(user: User = Depends(require_auth)):
        if user.role not in allowed_roles:
            raise HTTPException(status_code=403, detail="Access denied")
        return user
    return role_checker

def can_manage_products(user: User):
    return user.role in ['admin', 'storekeeper']

def can_manage_suppliers(user: User):
    return user.role in ['admin', 'storekeeper', 'accountant']

def can_manage_purchases(user: User):
    return user.role in ['admin', 'storekeeper', 'accountant']

def can_manage_manufacturing(user: User):
    return user.role in ['admin', 'storekeeper']

def can_edit_production_orders(user: User):
    return user.role in ['admin', 'accountant']

def can_view_financial_reports(user: User):
    return user.role in ['admin', 'accountant']

def can_manage_inventory(user: User):
    return user.role in ['admin', 'storekeeper']

def can_manage_users(user: User):
    return user.role == 'admin'

# Initialize default data
def init_default_data(db: Session):
    # Create admin user if not exists
    admin = db.query(User).filter(User.username == "admin").first()
    if not admin:
        admin = User(
            username="admin",
            full_name="مدير النظام",
            email="admin@inventory.com",
            hashed_password=get_password_hash("admin123"),
            role="admin"
        )
        db.add(admin)
        db.commit()

# Routes
@app.get("/", response_class=HTMLResponse)
async def home(request: Request, db: Session = Depends(get_db)):
    return RedirectResponse(url="/login")

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})

@app.post("/login")
async def login(request: Request, username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == username).first()
    if not user or not verify_password(password, user.hashed_password):
        return templates.TemplateResponse("login.html", {
            "request": request, 
            "error": "اسم المستخدم أو كلمة المرور غير صحيحة"
        })
    
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.username}, expires_delta=access_token_expires
    )
    
    response = RedirectResponse(url="/dashboard", status_code=302)
    response.set_cookie(key="access_token", value=access_token, httponly=True)
    return response

@app.get("/logout")
async def logout():
    response = RedirectResponse(url="/login")
    response.delete_cookie(key="access_token")
    return response

@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    # Get dashboard statistics
    total_products = db.query(Product).count()
    total_suppliers = db.query(Supplier).count()
    low_stock_products = db.query(Product).filter(Product.current_stock <= Product.min_quantity).count()
    recent_purchases = db.query(PurchaseInvoice).order_by(PurchaseInvoice.invoice_date.desc()).limit(5).all()
    
    from datetime import datetime
    current_date = datetime.now().strftime("%Y-%m-%d")
    
    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "user": user,
        "total_products": total_products,
        "total_suppliers": total_suppliers,
        "low_stock_products": low_stock_products,
        "recent_purchases": recent_purchases,
        "current_date": current_date
    })

# Product Management Routes
@app.get("/products", response_class=HTMLResponse)
async def products_list(request: Request, user: User = Depends(require_role(['admin', 'storekeeper'])), db: Session = Depends(get_db)):
    products = db.query(Product).all()
    return templates.TemplateResponse("products/list.html", {
        "request": request,
        "user": user,
        "products": products
    })

@app.get("/products/add", response_class=HTMLResponse)
async def add_product_form(request: Request, user: User = Depends(require_role(['admin', 'storekeeper'])), db: Session = Depends(get_db)):
    # Get raw materials (products that are not manufactured)
    raw_materials = db.query(Product).filter(Product.is_manufactured == False).all()
    
    return templates.TemplateResponse("products/add.html", {
        "request": request,
        "user": user,
        "raw_materials": raw_materials
    })

@app.post("/products/add")
async def add_product(request: Request, 
                     name: str = Form(...),
                     code: str = Form(...),
                     unit: str = Form(...),
                     min_quantity: float = Form(0),
                     unit_cost: float = Form(...),
                     description: str = Form(""),
                     is_manufactured: bool = Form(False),
                     user: User = Depends(require_role(['admin', 'storekeeper'])),
                     db: Session = Depends(get_db)):
    
    # Check if code already exists
    existing = db.query(Product).filter(Product.code == code).first()
    if existing:
        return templates.TemplateResponse("products/add.html", {
            "request": request,
            "user": user,
            "error": "كود المنتج موجود بالفعل"
        })
    
    # Create the product
    product = Product(
        name=name,
        code=code,
        unit=unit,
        min_quantity=min_quantity,
        unit_cost=unit_cost,
        current_stock=0.0,
        description=description,
        is_manufactured=is_manufactured
    )
    
    db.add(product)
    db.commit()
    
    return RedirectResponse(url="/products", status_code=302)

@app.get("/products/edit/{product_id}", response_class=HTMLResponse)
async def edit_product_form(product_id: int, request: Request, user: User = Depends(require_role(['admin', 'storekeeper'])), db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="المنتج غير موجود")
    
    return templates.TemplateResponse("products/edit.html", {
        "request": request,
        "user": user,
        "product": product
    })

@app.post("/products/edit/{product_id}")
async def edit_product(product_id: int,
                      request: Request,
                      name: str = Form(...),
                      code: str = Form(...),
                      unit: str = Form(...),
                      min_quantity: float = Form(0),
                      description: str = Form(""),
                      is_manufactured: bool = Form(False),
                      user: User = Depends(require_role(['admin', 'storekeeper'])),
                      db: Session = Depends(get_db)):
    
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="المنتج غير موجود")
    
    # Check if code already exists (excluding current product)
    existing = db.query(Product).filter(Product.code == code, Product.id != product_id).first()
    if existing:
        return templates.TemplateResponse("products/edit.html", {
            "request": request,
            "user": user,
            "product": product,
            "error": "كود المنتج موجود بالفعل"
        })
    
    product.name = name
    product.code = code
    product.unit = unit
    product.min_quantity = min_quantity
    product.description = description
    product.is_manufactured = is_manufactured
    
    db.commit()
    
    return RedirectResponse(url="/products", status_code=302)

@app.post("/products/{product_id}/delete")
async def delete_product(product_id: int, request: Request, user: User = Depends(require_role(['admin', 'storekeeper'])), db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="المنتج غير موجود")
    
    # Check if product has stock movements
    movements = db.query(StockMovement).filter(StockMovement.product_id == product_id).count()
    if movements > 0:
        raise HTTPException(status_code=400, detail="لا يمكن حذف المنتج لوجود حركات مخزون")
    
    db.delete(product)
    db.commit()
    
    return RedirectResponse(url="/products", status_code=302)

# Supplier Management Routes
@app.get("/suppliers", response_class=HTMLResponse)
async def suppliers_list(request: Request, user: User = Depends(require_role(['admin', 'storekeeper', 'accountant'])), db: Session = Depends(get_db)):
    suppliers = db.query(Supplier).all()
    return templates.TemplateResponse("suppliers/list.html", {
        "request": request,
        "user": user,
        "suppliers": suppliers
    })

@app.get("/suppliers/add", response_class=HTMLResponse)
async def add_supplier_form(request: Request, user: User = Depends(require_role(['admin', 'storekeeper', 'accountant'])), db: Session = Depends(get_db)):
    return templates.TemplateResponse("suppliers/add.html", {
        "request": request,
        "user": user
    })

@app.post("/suppliers/add")
async def add_supplier(request: Request,
                      name: str = Form(...),
                      contact_person: str = Form(...),
                      phone: str = Form(...),
                      email: str = Form(...),
                      address: str = Form(...),
                      user: User = Depends(require_role(['admin', 'storekeeper', 'accountant'])),
                      db: Session = Depends(get_db)):
    
    supplier = Supplier(
        name=name,
        contact_person=contact_person,
        phone=phone,
        email=email,
        address=address
    )
    
    db.add(supplier)
    db.commit()
    
    return RedirectResponse(url="/suppliers", status_code=302)

@app.get("/suppliers/{supplier_id}/edit", response_class=HTMLResponse)
async def edit_supplier_form(supplier_id: int, request: Request, user: User = Depends(require_role(['admin', 'storekeeper', 'accountant'])), db: Session = Depends(get_db)):
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="المورد غير موجود")
    
    return templates.TemplateResponse("suppliers/edit.html", {
        "request": request,
        "user": user,
        "supplier": supplier
    })

@app.post("/suppliers/{supplier_id}/edit")
async def edit_supplier(supplier_id: int,
                       request: Request,
                       name: str = Form(...),
                       contact_person: str = Form(...),
                       phone: str = Form(...),
                       email: str = Form(...),
                       address: str = Form(...),
                       user: User = Depends(require_role(['admin', 'storekeeper', 'accountant'])),
                       db: Session = Depends(get_db)):
    
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="المورد غير موجود")
    
    supplier.name = name
    supplier.contact_person = contact_person
    supplier.phone = phone
    supplier.address = address
    supplier.email = email
    
    db.commit()
    
    return RedirectResponse(url="/suppliers", status_code=302)

@app.post("/suppliers/{supplier_id}/delete")
async def delete_supplier(supplier_id: int, user: User = Depends(require_role(['admin', 'storekeeper', 'accountant'])), db: Session = Depends(get_db)):
    supplier = db.query(Supplier).filter(Supplier.id == supplier_id).first()
    if not supplier:
        raise HTTPException(status_code=404, detail="المورد غير موجود")
    
    # Check if supplier has purchase invoices
    purchases = db.query(PurchaseInvoice).filter(PurchaseInvoice.supplier_id == supplier_id).count()
    if purchases > 0:
        raise HTTPException(status_code=400, detail="لا يمكن حذف المورد لوجود فواتير شراء مرتبطة به")
    
    db.delete(supplier)
    db.commit()
    
    return RedirectResponse(url="/suppliers", status_code=302)

# Purchase Invoice Routes
@app.get("/purchases", response_class=HTMLResponse)
async def purchases_list(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    purchases = db.query(PurchaseInvoice).order_by(PurchaseInvoice.invoice_date.desc()).all()
    return templates.TemplateResponse("purchases/list.html", {
        "request": request,
        "user": user,
        "purchases": purchases
    })

@app.get("/purchases/add", response_class=HTMLResponse)
async def add_purchase_form(request: Request, user: User = Depends(require_role(['admin', 'storekeeper', 'accountant'])), db: Session = Depends(get_db)):
    suppliers = db.query(Supplier).all()
    products = db.query(Product).all()
    today = datetime.now().strftime('%Y-%m-%d')
    return templates.TemplateResponse("purchases/add.html", {
        "request": request,
        "user": user,
        "suppliers": suppliers,
        "products": products,
        "today": today
    })

@app.post("/purchases/add")
async def add_purchase(request: Request,
                      user: User = Depends(require_role(['admin', 'storekeeper', 'accountant'])),
                      db: Session = Depends(get_db)):
    
    print("🚀 Purchase add endpoint called!")
    print(f"User: {user.username if user else 'None'}")
    
    # Get form data directly from request
    form_data = await request.form()
    print(f"📝 Raw form data: {dict(form_data)}")
    
    # Extract form data manually
    invoice_number = form_data.get("invoice_number")
    supplier_id = int(form_data.get("supplier_id"))
    invoice_date = form_data.get("invoice_date")
    total_amount = float(form_data.get("total_amount"))
    notes = form_data.get("notes", "")
    
    # Extract arrays manually
    product_id = form_data.getlist("product_id[]")
    quantity = form_data.getlist("quantity[]")
    unit_price = form_data.getlist("unit_price[]")
    unit = form_data.getlist("unit[]")
    
    print(f"🔍 Extracted data:")
    print(f"  product_id: {product_id}")
    print(f"  quantity: {quantity}")
    print(f"  unit_price: {unit_price}")
    print(f"  unit: {unit}")
    
    # Get data for form re-display in case of error
    suppliers = db.query(Supplier).all()
    products = db.query(Product).all()
    today = datetime.now().strftime('%Y-%m-%d')
    
    # Check if invoice number already exists
    existing = db.query(PurchaseInvoice).filter(PurchaseInvoice.invoice_number == invoice_number).first()
    if existing:
        return templates.TemplateResponse("purchases/add.html", {
            "request": request,
            "user": user,
            "suppliers": suppliers,
            "products": products,
            "today": today,
            "error": "رقم الفاتورة موجود بالفعل"
        })
    
    # Debug: Print received data
    print(f"🔍 DEBUG: Received invoice data:")
    print(f"  invoice_number: {invoice_number}")
    print(f"  supplier_id: {supplier_id}")
    print(f"  total_amount: {total_amount}")
    print(f"  product_id: {product_id}")
    print(f"  quantity: {quantity}")
    print(f"  unit_price: {unit_price}")
    print(f"  unit: {unit}")
    print(f"  product_id type: {type(product_id)}")
    print(f"  product_id length: {len(product_id) if product_id else 0}")
    
    # Validate that we have invoice items
    if not product_id or not quantity or not unit_price or not unit:
        print("❌ Validation failed: Missing invoice items")
        return templates.TemplateResponse("purchases/add.html", {
            "request": request,
            "user": user,
            "suppliers": suppliers,
            "products": products,
            "today": today,
            "error": "يجب إضافة صنف واحد على الأقل للفاتورة مع تحديد جميع البيانات"
        })
    
    # Additional validation: check if arrays have valid data
    valid_items = 0
    for i in range(len(product_id)):
        if (i < len(quantity) and i < len(unit_price) and i < len(unit) and
            product_id[i] and quantity[i] and unit_price[i] and unit[i]):
            valid_items += 1
    
    if valid_items == 0:
        print("❌ Validation failed: No valid invoice items found")
        return templates.TemplateResponse("purchases/add.html", {
            "request": request,
            "user": user,
            "suppliers": suppliers,
            "products": products,
            "today": today,
            "error": "يجب إضافة صنف واحد على الأقل للفاتورة مع تحديد جميع البيانات"
        })
    
    print(f"✅ Validation passed: {valid_items} valid items found")
    
    # Parse invoice date
    try:
        invoice_date_obj = datetime.strptime(invoice_date, '%Y-%m-%d')
    except ValueError:
        invoice_date_obj = datetime.now()
    
    # Create the purchase invoice
    purchase = PurchaseInvoice(
        invoice_number=invoice_number,
        supplier_id=supplier_id,
        total_amount=total_amount,
        invoice_date=invoice_date_obj,
        notes=notes
    )
    
    db.add(purchase)
    db.commit()
    db.refresh(purchase)
    
    # Add invoice items and update stock
    for i, prod_id in enumerate(product_id):
        if prod_id and i < len(quantity) and i < len(unit_price) and i < len(unit):
            try:
                prod_id_int = int(prod_id)
                qty_float = float(quantity[i])
                price_float = float(unit_price[i])
                unit_str = unit[i] if i < len(unit) else ""
                
                if qty_float <= 0 or price_float < 0 or not unit_str:
                    continue
                
                # Verify product exists
                product = db.query(Product).filter(Product.id == prod_id_int).first()
                if not product:
                    continue
                
                # Update product unit if different
                if product.unit != unit_str:
                    product.unit = unit_str
                
                # Create invoice item
                item = PurchaseInvoiceItem(
                    invoice_id=purchase.id,
                    product_id=prod_id_int,
                    quantity=qty_float,
                    unit_price=price_float,
                    total_price=qty_float * price_float
                )
                db.add(item)
                
                # Update product stock and cost with price history tracking
                old_unit_cost = product.unit_cost
                old_total_cost = product.current_stock * product.unit_cost
                new_total_cost = old_total_cost + (qty_float * price_float)
                new_total_quantity = product.current_stock + qty_float
                
                if new_total_quantity > 0:
                    new_unit_cost = new_total_cost / new_total_quantity
                    
                    # Record price change if significant
                    if abs(old_unit_cost - new_unit_cost) > 0.001:
                        price_history = PriceHistory(
                            product_id=prod_id_int,
                            old_price=old_unit_cost,
                            new_price=new_unit_cost,
                            change_reason=f"purchase_invoice_{invoice_number}",
                            user_id=user.id
                        )
                        db.add(price_history)
                    
                    product.unit_cost = new_unit_cost
                
                product.current_stock = new_total_quantity
                
                # Create stock movement
                movement = StockMovement(
                    product_id=prod_id_int,
                    movement_type="purchase",
                    quantity=qty_float,
                    unit_cost=price_float,
                    reference_id=purchase.id,
                    reference_type="purchase_invoice"
                )
                db.add(movement)
                
            except (ValueError, TypeError):
                continue
    
    db.commit()
    
    return RedirectResponse(url="/purchases", status_code=302)

@app.post("/purchases/{purchase_id}/cancel")
async def cancel_purchase(purchase_id: int, request: Request, user: User = Depends(require_role(['admin', 'storekeeper', 'accountant'])), db: Session = Depends(get_db)):
    purchase = db.query(PurchaseInvoice).filter(PurchaseInvoice.id == purchase_id).first()
    if not purchase:
        raise HTTPException(status_code=404, detail="الفاتورة غير موجودة")
    
    if purchase.is_posted:
        raise HTTPException(status_code=400, detail="لا يمكن إلغاء فاتورة مرحلة")
    
    # Reverse stock movements
    items = db.query(PurchaseInvoiceItem).filter(PurchaseInvoiceItem.invoice_id == purchase_id).all()
    for item in items:
        product = db.query(Product).filter(Product.id == item.product_id).first()
        if product:
            # Reverse the stock increase
            product.current_stock -= item.quantity
            
            # Recalculate unit cost without this purchase
            remaining_stock = product.current_stock
            if remaining_stock > 0:
                # Find other purchases for this product to recalculate average cost
                other_movements = db.query(StockMovement).filter(
                    StockMovement.product_id == item.product_id,
                    StockMovement.movement_type == "purchase",
                    StockMovement.reference_id != purchase_id
                ).all()
                
                total_cost = 0
                total_qty = 0
                for movement in other_movements:
                    total_cost += movement.quantity * movement.unit_cost
                    total_qty += movement.quantity
                
                if total_qty > 0:
                    product.unit_cost = total_cost / total_qty
                else:
                    product.unit_cost = 0
            else:
                product.unit_cost = 0
    
    # Delete stock movements
    db.query(StockMovement).filter(
        StockMovement.reference_id == purchase_id,
        StockMovement.reference_type == "purchase_invoice"
    ).delete()
    
    # Delete invoice items
    db.query(PurchaseInvoiceItem).filter(PurchaseInvoiceItem.invoice_id == purchase_id).delete()
    
    # Delete the invoice
    db.delete(purchase)
    db.commit()
    
    return RedirectResponse(url="/purchases", status_code=302)

@app.get("/purchases/{purchase_id}/edit", response_class=HTMLResponse)
async def edit_purchase_form(purchase_id: int, request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    purchase = db.query(PurchaseInvoice).filter(PurchaseInvoice.id == purchase_id).first()
    if not purchase:
        raise HTTPException(status_code=404, detail="الفاتورة غير موجودة")
    
    suppliers = db.query(Supplier).all()
    products = db.query(Product).all()
    
    return templates.TemplateResponse("purchases/edit.html", {
        "request": request,
        "user": user,
        "purchase": purchase,
        "suppliers": suppliers,
        "products": products
    })

@app.post("/purchases/{purchase_id}/add_item")
async def add_purchase_item(purchase_id: int,
                           product_id: int = Form(...),
                           quantity: float = Form(...),
                           unit_price: float = Form(...),
                           unit: str = Form(...),
                           user: User = Depends(require_role(['admin', 'storekeeper', 'accountant'])),
                           db: Session = Depends(get_db)):
    
    purchase = db.query(PurchaseInvoice).filter(PurchaseInvoice.id == purchase_id).first()
    if not purchase or purchase.is_posted:
        raise HTTPException(status_code=400, detail="لا يمكن تعديل فاتورة مرحلة")
    
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="المنتج غير موجود")
    
    # Check if item already exists
    existing_item = db.query(PurchaseInvoiceItem).filter(
        PurchaseInvoiceItem.invoice_id == purchase_id,
        PurchaseInvoiceItem.product_id == product_id
    ).first()
    
    if existing_item:
        # Update existing item quantity
        old_quantity = existing_item.quantity
        existing_item.quantity += quantity
        existing_item.unit_price = unit_price
        existing_item.total_price = existing_item.quantity * unit_price
        
        # Update product unit if different
        if product.unit != unit:
            product.unit = unit
        
        # Update stock immediately for draft invoices
        product.current_stock += quantity
        
        # Update unit cost with weighted average
        old_total_cost = (product.current_stock - quantity) * product.unit_cost
        new_total_cost = old_total_cost + (quantity * unit_price)
        if product.current_stock > 0:
            product.unit_cost = new_total_cost / product.current_stock
        
        # Create stock movement record
        movement = StockMovement(
            product_id=product_id,
            movement_type="purchase",
            quantity=quantity,
            unit_cost=unit_price,
            reference_id=purchase_id,
            reference_type="purchase_invoice_draft"
        )
        db.add(movement)
        
    else:
        # Add new item
        item = PurchaseInvoiceItem(
            invoice_id=purchase_id,
            product_id=product_id,
            quantity=quantity,
            unit_price=unit_price,
            total_price=quantity * unit_price
        )
        db.add(item)
        
        # Update product unit if different
        if product.unit != unit:
            product.unit = unit
        
        # Update stock immediately for draft invoices
        old_total_cost = product.current_stock * product.unit_cost
        new_total_cost = old_total_cost + (quantity * unit_price)
        product.current_stock += quantity
        
        # Update unit cost with weighted average
        if product.current_stock > 0:
            product.unit_cost = new_total_cost / product.current_stock
        
        # Create stock movement record
        movement = StockMovement(
            product_id=product_id,
            movement_type="purchase",
            quantity=quantity,
            unit_cost=unit_price,
            reference_id=purchase_id,
            reference_type="purchase_invoice_draft"
        )
        db.add(movement)
    
    # Update invoice total
    total = db.query(func.sum(PurchaseInvoiceItem.total_price)).filter(
        PurchaseInvoiceItem.invoice_id == purchase_id
    ).scalar() or 0
    purchase.total_amount = total
    
    db.commit()
    
    return RedirectResponse(url=f"/purchases/{purchase_id}/edit", status_code=302)

@app.post("/purchases/{purchase_id}/remove_item/{item_id}")
async def remove_purchase_item(purchase_id: int, item_id: int, user: User = Depends(require_role(['admin', 'storekeeper', 'accountant'])), db: Session = Depends(get_db)):
    purchase = db.query(PurchaseInvoice).filter(PurchaseInvoice.id == purchase_id).first()
    if not purchase or purchase.is_posted:
        raise HTTPException(status_code=400, detail="لا يمكن تعديل فاتورة مرحلة")
    
    item = db.query(PurchaseInvoiceItem).filter(PurchaseInvoiceItem.id == item_id).first()
    if item:
        product = db.query(Product).filter(Product.id == item.product_id).first()
        if product:
            # Reverse stock changes for draft invoices
            product.current_stock -= item.quantity
            
            # Recalculate unit cost without this item
            if product.current_stock > 0:
                # Find other movements for this product to recalculate average cost
                other_movements = db.query(StockMovement).filter(
                    StockMovement.product_id == item.product_id,
                    StockMovement.movement_type == "purchase",
                    StockMovement.reference_id != purchase_id
                ).all()
                
                total_cost = 0
                total_qty = 0
                for movement in other_movements:
                    total_cost += movement.quantity * movement.unit_cost
                    total_qty += movement.quantity
                
                if total_qty > 0:
                    product.unit_cost = total_cost / total_qty
                else:
                    product.unit_cost = 0
            else:
                product.unit_cost = 0
        
        # Delete related stock movements
        db.query(StockMovement).filter(
            StockMovement.reference_id == purchase_id,
            StockMovement.reference_type == "purchase_invoice_draft",
            StockMovement.product_id == item.product_id,
            StockMovement.quantity == item.quantity
        ).delete()
        
        db.delete(item)
        
        # Update invoice total
        total = db.query(func.sum(PurchaseInvoiceItem.total_price)).filter(
            PurchaseInvoiceItem.invoice_id == purchase_id
        ).scalar() or 0
        purchase.total_amount = total
        
        db.commit()
    
    return RedirectResponse(url=f"/purchases/{purchase_id}/edit", status_code=302)

@app.post("/purchases/{purchase_id}/post")
async def post_purchase(purchase_id: int, user: User = Depends(require_role(['admin', 'storekeeper', 'accountant'])), db: Session = Depends(get_db)):
    purchase = db.query(PurchaseInvoice).filter(PurchaseInvoice.id == purchase_id).first()
    if not purchase:
        raise HTTPException(status_code=404, detail="الفاتورة غير موجودة")
    
    if purchase.is_posted:
        raise HTTPException(status_code=400, detail="الفاتورة مرحلة بالفعل")
    
    if not purchase.items:
        raise HTTPException(status_code=400, detail="لا يمكن ترحيل فاتورة فارغة")
    
    # Update stock movement records from draft to posted
    for item in purchase.items:
        # Update existing draft stock movements to posted
        draft_movements = db.query(StockMovement).filter(
            StockMovement.reference_id == purchase_id,
            StockMovement.reference_type == "purchase_invoice_draft",
            StockMovement.product_id == item.product_id
        ).all()
        
        for movement in draft_movements:
            movement.reference_type = "purchase_invoice"
    
    # Mark invoice as posted
    purchase.is_posted = True
    
    db.commit()
    
    return RedirectResponse(url="/purchases", status_code=302)

# Issue Slip Routes
@app.get("/issues", response_class=HTMLResponse)
async def issues_list(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    issues = db.query(IssueSlip).order_by(IssueSlip.issue_date.desc()).all()
    return templates.TemplateResponse("issues/list.html", {
        "request": request,
        "user": user,
        "issues": issues
    })

@app.get("/issues/add", response_class=HTMLResponse)
async def add_issue_form(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    products = db.query(Product).filter(Product.current_stock > 0).all()
    return templates.TemplateResponse("issues/add.html", {
        "request": request,
        "user": user,
        "products": products
    })

@app.post("/issues/add")
async def add_issue(request: Request,
                   slip_number: str = Form(...),
                   issued_by: str = Form(...),
                   notes: str = Form(""),
                   user: User = Depends(require_auth),
                   db: Session = Depends(get_db)):
    
    # Check if slip number already exists
    existing = db.query(IssueSlip).filter(IssueSlip.slip_number == slip_number).first()
    if existing:
        products = db.query(Product).filter(Product.current_stock > 0).all()
        return templates.TemplateResponse("issues/add.html", {
            "request": request,
            "user": user,
            "products": products,
            "error": "رقم السند موجود بالفعل"
        })
    
    issue = IssueSlip(
        slip_number=slip_number,
        issued_by=issued_by,
        notes=notes
    )
    
    db.add(issue)
    db.commit()
    db.refresh(issue)
    
    return RedirectResponse(url=f"/issues/{issue.id}/edit", status_code=302)

@app.get("/issues/{issue_id}/edit", response_class=HTMLResponse)
async def edit_issue_form(issue_id: int, request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    issue = db.query(IssueSlip).filter(IssueSlip.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="السند غير موجود")
    
    products = db.query(Product).filter(Product.current_stock > 0).all()
    
    return templates.TemplateResponse("issues/edit.html", {
        "request": request,
        "user": user,
        "issue": issue,
        "products": products
    })

@app.post("/issues/{issue_id}/add_item")
async def add_issue_item(issue_id: int,
                        product_id: int = Form(...),
                        quantity: float = Form(...),
                        user: User = Depends(require_auth),
                        db: Session = Depends(get_db)):
    
    issue = db.query(IssueSlip).filter(IssueSlip.id == issue_id).first()
    if not issue or issue.is_posted:
        raise HTTPException(status_code=400, detail="لا يمكن تعديل سند مرحل")
    
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="المنتج غير موجود")
    
    if quantity > product.current_stock:
        raise HTTPException(status_code=400, detail=f"الكمية المطلوبة أكبر من المخزون المتاح ({product.current_stock})")
    
    # Check if item already exists
    existing_item = db.query(IssueSlipItem).filter(
        IssueSlipItem.slip_id == issue_id,
        IssueSlipItem.product_id == product_id
    ).first()
    
    if existing_item:
        # Update existing item
        new_quantity = existing_item.quantity + quantity
        if new_quantity > product.current_stock:
            raise HTTPException(status_code=400, detail=f"إجمالي الكمية أكبر من المخزون المتاح ({product.current_stock})")
        existing_item.quantity = new_quantity
        existing_item.unit_cost = product.unit_cost
    else:
        # Add new item
        item = IssueSlipItem(
            slip_id=issue_id,
            product_id=product_id,
            quantity=quantity,
            unit_cost=product.unit_cost
        )
        db.add(item)
    
    db.commit()
    
    return RedirectResponse(url=f"/issues/{issue_id}/edit", status_code=302)

@app.post("/issues/{issue_id}/remove_item/{item_id}")
async def remove_issue_item(issue_id: int, item_id: int, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    issue = db.query(IssueSlip).filter(IssueSlip.id == issue_id).first()
    if not issue or issue.is_posted:
        raise HTTPException(status_code=400, detail="لا يمكن تعديل سند مرحل")
    
    item = db.query(IssueSlipItem).filter(IssueSlipItem.id == item_id).first()
    if item:
        db.delete(item)
        db.commit()
    
    return RedirectResponse(url=f"/issues/{issue_id}/edit", status_code=302)

@app.post("/issues/{issue_id}/post")
async def post_issue(issue_id: int, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    issue = db.query(IssueSlip).filter(IssueSlip.id == issue_id).first()
    if not issue:
        raise HTTPException(status_code=404, detail="السند غير موجود")
    
    if issue.is_posted:
        raise HTTPException(status_code=400, detail="السند مرحل بالفعل")
    
    if not issue.items:
        raise HTTPException(status_code=400, detail="لا يمكن ترحيل سند فارغ")
    
    # Update inventory and create stock movements
    for item in issue.items:
        product = item.product
        
        # Check if enough stock is available
        if item.quantity > product.current_stock:
            raise HTTPException(status_code=400, detail=f"لا يوجد مخزون كافي للمنتج {product.name}")
        
        # Update product stock
        product.current_stock -= item.quantity
        
        # Create stock movement record
        movement = StockMovement(
            product_id=product.id,
            movement_type="issue",
            quantity=-item.quantity,  # Negative for outbound
            unit_cost=item.unit_cost,
            reference_id=issue.id,
            reference_type="issue_slip"
        )
        db.add(movement)
    
    # Mark issue as posted
    issue.is_posted = True
    
    db.commit()
    
    return RedirectResponse(url="/issues", status_code=302)

# Manufacturing Routes (BOM - Bill of Materials)
@app.get("/manufacturing", response_class=HTMLResponse)
async def manufacturing_dashboard(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    manufactured_products = db.query(Product).filter(Product.is_manufactured == True).all()
    production_orders = db.query(ProductionOrder).order_by(ProductionOrder.production_date.desc()).limit(10).all()
    
    return templates.TemplateResponse("manufacturing/dashboard.html", {
        "request": request,
        "user": user,
        "manufactured_products": manufactured_products,
        "production_orders": production_orders
    })

@app.get("/manufacturing/bom", response_class=HTMLResponse)
async def bom_list(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    # Get all manufactured products with their BOM
    manufactured_products = db.query(Product).filter(Product.is_manufactured == True).all()
    bom_data = {}
    
    for product in manufactured_products:
        bom_items = db.query(BillOfMaterials).filter(BillOfMaterials.product_id == product.id).all()
        bom_data[product.id] = bom_items
    
    return templates.TemplateResponse("manufacturing/bom_list.html", {
        "request": request,
        "user": user,
        "manufactured_products": manufactured_products,
        "bom_data": bom_data
    })

@app.get("/manufacturing/bom/{product_id}/edit", response_class=HTMLResponse)
async def edit_bom_form(product_id: int, request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id, Product.is_manufactured == True).first()
    if not product:
        raise HTTPException(status_code=404, detail="المنتج غير موجود أو غير مصنع")
    
    bom_items = db.query(BillOfMaterials).filter(BillOfMaterials.product_id == product_id).all()
    raw_materials = db.query(Product).filter(Product.is_manufactured == False).all()
    
    return templates.TemplateResponse("manufacturing/bom_edit.html", {
        "request": request,
        "user": user,
        "product": product,
        "bom_items": bom_items,
        "raw_materials": raw_materials
    })

@app.post("/manufacturing/bom/{product_id}/add_item")
async def add_bom_item(product_id: int,
                      raw_material_id: int = Form(...),
                      quantity_required: float = Form(...),
                      user: User = Depends(require_auth),
                      db: Session = Depends(get_db)):
    
    # Check if product exists and is manufactured
    product = db.query(Product).filter(Product.id == product_id, Product.is_manufactured == True).first()
    if not product:
        raise HTTPException(status_code=404, detail="المنتج غير موجود أو ليس منتجاً مصنعاً")
    
    # Check if raw material exists and is not manufactured
    raw_material = db.query(Product).filter(Product.id == raw_material_id, Product.is_manufactured == False).first()
    if not raw_material:
        raise HTTPException(status_code=404, detail="المادة الخام غير موجودة أو ليست مادة خام")
    
    # Check if this combination already exists
    existing = db.query(BillOfMaterials).filter(
        BillOfMaterials.product_id == product_id,
        BillOfMaterials.raw_material_id == raw_material_id
    ).first()
    
    if existing:
        # Update existing quantity
        existing.quantity_required = quantity_required
    else:
        # Create new BOM item
        bom_item = BillOfMaterials(
            product_id=product_id,
            raw_material_id=raw_material_id,
            quantity_required=quantity_required
        )
        db.add(bom_item)
    
    db.commit()
    
    return RedirectResponse(url=f"/manufacturing/bom/{product_id}/edit", status_code=302)

@app.post("/manufacturing/bom/{product_id}/remove_item/{bom_id}")
async def remove_bom_item(product_id: int, bom_id: int, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    bom_item = db.query(BillOfMaterials).filter(BillOfMaterials.id == bom_id).first()
    if bom_item:
        db.delete(bom_item)
        db.commit()
    
    return RedirectResponse(url=f"/manufacturing/bom/{product_id}/edit", status_code=302)

@app.post("/manufacturing/bom/update_item/{bom_id}")
async def update_bom_item(bom_id: int, request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    try:
        data = await request.json()
        quantity_required = data.get("quantity_required")
        
        if not quantity_required or quantity_required <= 0:
            raise HTTPException(status_code=400, detail="الكمية يجب أن تكون أكبر من صفر")
        
        bom_item = db.query(BillOfMaterials).filter(BillOfMaterials.id == bom_id).first()
        if not bom_item:
            raise HTTPException(status_code=404, detail="العنصر غير موجود")
        
        bom_item.quantity_required = quantity_required
        db.commit()
        
        return {"status": "success", "message": "تم تحديث الكمية بنجاح"}
    except Exception as e:
        raise HTTPException(status_code=500, detail="حدث خطأ في تحديث الكمية")

# Production Orders Routes
@app.get("/manufacturing/production", response_class=HTMLResponse)
async def production_orders_list(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    orders = db.query(ProductionOrder).order_by(ProductionOrder.production_date.desc()).all()
    return templates.TemplateResponse("manufacturing/production_list.html", {
        "request": request,
        "user": user,
        "orders": orders
    })

@app.get("/manufacturing/production/add", response_class=HTMLResponse)
async def add_production_order_form(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    manufactured_products = db.query(Product).filter(Product.is_manufactured == True).all()
    return templates.TemplateResponse("manufacturing/production_add.html", {
        "request": request,
        "user": user,
        "manufactured_products": manufactured_products
    })

@app.post("/manufacturing/production/add")
async def add_production_order(request: Request,
                              order_number: str = Form(...),
                              product_id: int = Form(...),
                              quantity_to_produce: float = Form(...),
                              notes: str = Form(""),
                              user: User = Depends(require_auth),
                              db: Session = Depends(get_db)):
    
    # Check if order number already exists
    existing = db.query(ProductionOrder).filter(ProductionOrder.order_number == order_number).first()
    if existing:
        manufactured_products = db.query(Product).filter(Product.is_manufactured == True).all()
        return templates.TemplateResponse("manufacturing/production_add.html", {
            "request": request,
            "user": user,
            "manufactured_products": manufactured_products,
            "error": "رقم أمر الإنتاج موجود بالفعل"
        })
    
    # Check if product has BOM
    bom_items = db.query(BillOfMaterials).filter(BillOfMaterials.product_id == product_id).count()
    if bom_items == 0:
        manufactured_products = db.query(Product).filter(Product.is_manufactured == True).all()
        return templates.TemplateResponse("manufacturing/production_add.html", {
            "request": request,
            "user": user,
            "manufactured_products": manufactured_products,
            "error": "المنتج لا يحتوي على وصفة إنتاج (BOM). يرجى إضافة الوصفة أولاً"
        })
    
    order = ProductionOrder(
        order_number=order_number,
        product_id=product_id,
        quantity_to_produce=quantity_to_produce,
        notes=notes
    )
    
    db.add(order)
    db.commit()
    
    return RedirectResponse(url="/manufacturing/production", status_code=302)

@app.post("/manufacturing/production/{order_id}/post")
async def post_production_order(order_id: int, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    order = db.query(ProductionOrder).filter(ProductionOrder.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="أمر الإنتاج غير موجود")
    
    if order.is_posted:
        raise HTTPException(status_code=400, detail="أمر الإنتاج مرحل بالفعل")
    
    # Get BOM for the product
    bom_items = db.query(BillOfMaterials).filter(BillOfMaterials.product_id == order.product_id).all()
    if not bom_items:
        raise HTTPException(status_code=400, detail="المنتج لا يحتوي على وصفة إنتاج")
    
    total_cost = 0
    
    # Check availability and calculate cost
    for bom_item in bom_items:
        required_quantity = bom_item.quantity_required * order.quantity_to_produce
        raw_material = bom_item.raw_material
        
        if raw_material.current_stock < required_quantity:
            raise HTTPException(status_code=400, detail=f"لا يوجد مخزون كافي من {raw_material.name}. المطلوب: {required_quantity}, المتاح: {raw_material.current_stock}")
        
        total_cost += required_quantity * raw_material.unit_cost
    
    # Consume raw materials and create stock movements
    for bom_item in bom_items:
        required_quantity = bom_item.quantity_required * order.quantity_to_produce
        raw_material = bom_item.raw_material
        
        # Update raw material stock
        raw_material.current_stock -= required_quantity
        
        # Create stock movement for raw material consumption
        movement = StockMovement(
            product_id=raw_material.id,
            movement_type="production",
            quantity=-required_quantity,
            unit_cost=raw_material.unit_cost,
            reference_id=order.id,
            reference_type="production_order"
        )
        db.add(movement)
    
    # Add finished product to inventory
    finished_product = order.product
    unit_cost = total_cost / order.quantity_to_produce if order.quantity_to_produce > 0 else 0
    
    # Update finished product stock and cost
    old_total_cost = finished_product.current_stock * finished_product.unit_cost
    new_total_cost = old_total_cost + total_cost
    new_total_quantity = finished_product.current_stock + order.quantity_to_produce
    
    if new_total_quantity > 0:
        finished_product.unit_cost = new_total_cost / new_total_quantity
    finished_product.current_stock = new_total_quantity
    
    # Create stock movement for finished product
    movement = StockMovement(
        product_id=finished_product.id,
        movement_type="production",
        quantity=order.quantity_to_produce,
        unit_cost=unit_cost,
        reference_id=order.id,
        reference_type="production_order"
    )
    db.add(movement)
    
    # Update order
    order.is_posted = True
    order.total_cost = total_cost
    
    db.commit()
    
    return RedirectResponse(url="/manufacturing/production", status_code=302)

@app.get("/manufacturing/production/{order_id}/edit", response_class=HTMLResponse)
async def edit_production_order_form(order_id: int, request: Request, user: User = Depends(require_role(['admin', 'accountant'])), db: Session = Depends(get_db)):
    order = db.query(ProductionOrder).filter(ProductionOrder.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="أمر الإنتاج غير موجود")
    
    if order.is_posted:
        raise HTTPException(status_code=400, detail="لا يمكن تعديل أمر إنتاج مرحل")
    
    manufactured_products = db.query(Product).filter(Product.is_manufactured == True).all()
    return templates.TemplateResponse("manufacturing/production_edit.html", {
        "request": request,
        "user": user,
        "order": order,
        "manufactured_products": manufactured_products
    })

@app.post("/manufacturing/production/{order_id}/edit")
async def edit_production_order(order_id: int, request: Request,
                              order_number: str = Form(...),
                              product_id: int = Form(...),
                              quantity_to_produce: float = Form(...),
                              notes: str = Form(""),
                              user: User = Depends(require_role(['admin', 'accountant'])),
                              db: Session = Depends(get_db)):
    
    order = db.query(ProductionOrder).filter(ProductionOrder.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="أمر الإنتاج غير موجود")
    
    if order.is_posted:
        raise HTTPException(status_code=400, detail="لا يمكن تعديل أمر إنتاج مرحل")
    
    # Check if order number already exists (excluding current order)
    existing = db.query(ProductionOrder).filter(
        ProductionOrder.order_number == order_number,
        ProductionOrder.id != order_id
    ).first()
    if existing:
        manufactured_products = db.query(Product).filter(Product.is_manufactured == True).all()
        return templates.TemplateResponse("manufacturing/production_edit.html", {
            "request": request,
            "user": user,
            "order": order,
            "manufactured_products": manufactured_products,
            "error": "رقم الأمر موجود بالفعل"
        })
    
    # Check if product has BOM
    bom_items = db.query(BillOfMaterials).filter(BillOfMaterials.product_id == product_id).count()
    if bom_items == 0:
        manufactured_products = db.query(Product).filter(Product.is_manufactured == True).all()
        return templates.TemplateResponse("manufacturing/production_edit.html", {
            "request": request,
            "user": user,
            "order": order,
            "manufactured_products": manufactured_products,
            "error": "المنتج لا يحتوي على وصفة إنتاج (BOM). يرجى إضافة الوصفة أولاً"
        })
    
    # Update order
    order.order_number = order_number
    order.product_id = product_id
    order.quantity_to_produce = quantity_to_produce
    order.notes = notes
    
    db.commit()
    
    return RedirectResponse(url="/manufacturing/production", status_code=302)

@app.post("/manufacturing/production/{order_id}/cancel")
async def cancel_production_order(order_id: int, user: User = Depends(require_role(['admin', 'accountant'])), db: Session = Depends(get_db)):
    order = db.query(ProductionOrder).filter(ProductionOrder.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="أمر الإنتاج غير موجود")
    
    if order.is_posted:
        raise HTTPException(status_code=400, detail="لا يمكن إلغاء أمر إنتاج مرحل")
    
    # Delete the production order
    db.delete(order)
    db.commit()
    
    return RedirectResponse(url="/manufacturing/production", status_code=302)

# Users Routes
@app.get("/users", response_class=HTMLResponse)
async def users_list(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    if user.role != 'admin':
        raise HTTPException(status_code=403, detail="Access denied")
    
    users = db.query(User).all()
    return templates.TemplateResponse("users/list.html", {
        "request": request,
        "user": user,
        "users": users
    })

@app.get("/users/add", response_class=HTMLResponse)
async def add_user_form(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    if user.role != 'admin':
        raise HTTPException(status_code=403, detail="Access denied")
    
    return templates.TemplateResponse("users/add.html", {
        "request": request,
        "user": user
    })

@app.post("/users/add")
async def add_user(request: Request,
                  username: str = Form(...),
                  full_name: str = Form(...),
                  email: str = Form(...),
                  password: str = Form(...),
                  role: str = Form(...),
                  user: User = Depends(require_auth),
                  db: Session = Depends(get_db)):
    
    if user.role != 'admin':
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Check if username already exists
    existing_user = db.query(User).filter(User.username == username).first()
    if existing_user:
        return templates.TemplateResponse("users/add.html", {
            "request": request,
            "user": user,
            "error": "اسم المستخدم موجود بالفعل"
        })
    
    # Check if email already exists
    existing_email = db.query(User).filter(User.email == email).first()
    if existing_email:
        return templates.TemplateResponse("users/add.html", {
            "request": request,
            "user": user,
            "error": "البريد الإلكتروني موجود بالفعل"
        })
    
    hashed_password = pwd_context.hash(password)
    new_user = User(
        username=username,
        full_name=full_name,
        email=email,
        hashed_password=hashed_password,
        role=role
    )
    
    db.add(new_user)
    db.commit()
    
    return RedirectResponse(url="/users", status_code=302)

@app.get("/users/toggle-status/{user_id}")
async def toggle_user_status(user_id: int, request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    if user.role != 'admin':
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Don't allow deactivating self
    if user.id == user_id:
        raise HTTPException(status_code=400, detail="Cannot deactivate yourself")
    
    user_to_toggle = db.query(User).filter(User.id == user_id).first()
    if not user_to_toggle:
        raise HTTPException(status_code=404, detail="User not found")
    
    user_to_toggle.is_active = not user_to_toggle.is_active
    db.commit()
    
    return RedirectResponse(url="/users", status_code=302)

@app.get("/users/edit/{user_id}", response_class=HTMLResponse)
async def edit_user_form(user_id: int, request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    if user.role != 'admin':
        raise HTTPException(status_code=403, detail="Access denied")
    
    user_to_edit = db.query(User).filter(User.id == user_id).first()
    if not user_to_edit:
        raise HTTPException(status_code=404, detail="User not found")
    
    return templates.TemplateResponse("users/edit.html", {
        "request": request,
        "user": user,
        "user_to_edit": user_to_edit
    })

@app.post("/users/edit/{user_id}")
async def edit_user(user_id: int, request: Request,
                   username: str = Form(...),
                   full_name: str = Form(...),
                   email: str = Form(...),
                   role: str = Form(...),
                   password: str = Form(""),
                   user: User = Depends(require_auth), 
                   db: Session = Depends(get_db)):
    if user.role != 'admin':
        raise HTTPException(status_code=403, detail="Access denied")
    
    user_to_edit = db.query(User).filter(User.id == user_id).first()
    if not user_to_edit:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Check if username already exists (excluding current user)
    existing_user = db.query(User).filter(User.username == username, User.id != user_id).first()
    if existing_user:
        return templates.TemplateResponse("users/edit.html", {
            "request": request,
            "user": user,
            "user_to_edit": user_to_edit,
            "error": "اسم المستخدم موجود بالفعل"
        })
    
    # Check if email already exists (excluding current user)
    existing_email = db.query(User).filter(User.email == email, User.id != user_id).first()
    if existing_email:
        return templates.TemplateResponse("users/edit.html", {
            "request": request,
            "user": user,
            "user_to_edit": user_to_edit,
            "error": "البريد الإلكتروني موجود بالفعل"
        })
    
    # Update user data
    user_to_edit.username = username
    user_to_edit.full_name = full_name
    user_to_edit.email = email
    user_to_edit.role = role
    
    # Update password if provided
    if password.strip():
        user_to_edit.hashed_password = pwd_context.hash(password)
    
    db.commit()
    
    return RedirectResponse(url="/users", status_code=302)

@app.post("/users/delete/{user_id}")
async def delete_user(user_id: int, request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    if user.role != 'admin':
        raise HTTPException(status_code=403, detail="Access denied")
    
    # Don't allow deleting self
    if user.id == user_id:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")
    
    user_to_delete = db.query(User).filter(User.id == user_id).first()
    if not user_to_delete:
        raise HTTPException(status_code=404, detail="User not found")
    
    db.delete(user_to_delete)
    db.commit()
    
    return RedirectResponse(url="/users", status_code=302)

# Inventory Routes
@app.get("/inventory", response_class=HTMLResponse)
async def inventory_dashboard(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    # Get all products with stock information
    products = db.query(Product).all()
    
    # Categorize products
    raw_materials = [p for p in products if not p.is_manufactured]
    finished_products = [p for p in products if p.is_manufactured]
    
    # Calculate totals
    total_raw_value = sum(p.current_stock * p.unit_cost for p in raw_materials)
    total_finished_value = sum(p.current_stock * p.unit_cost for p in finished_products)
    total_inventory_value = total_raw_value + total_finished_value
    
    # Low stock items
    low_stock_items = [p for p in products if p.current_stock <= p.min_quantity]
    
    return templates.TemplateResponse("inventory/dashboard.html", {
        "request": request,
        "user": user,
        "raw_materials": raw_materials,
        "finished_products": finished_products,
        "total_raw_value": total_raw_value,
        "total_finished_value": total_finished_value,
        "total_inventory_value": total_inventory_value,
        "low_stock_items": low_stock_items
    })

@app.get("/inventory/raw-materials", response_class=HTMLResponse)
async def raw_materials_view(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    raw_materials = db.query(Product).filter(Product.is_manufactured == False).all()
    total_value = sum(p.current_stock * p.unit_cost for p in raw_materials)
    
    return templates.TemplateResponse("inventory/raw_materials.html", {
        "request": request,
        "user": user,
        "raw_materials": raw_materials,
        "total_value": total_value
    })

@app.get("/inventory/finished-products", response_class=HTMLResponse)
async def finished_products_view(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    finished_products = db.query(Product).filter(Product.is_manufactured == True).all()
    total_value = sum(p.current_stock * p.unit_cost for p in finished_products)
    
    return templates.TemplateResponse("inventory/finished_products.html", {
        "request": request,
        "user": user,
        "finished_products": finished_products,
        "total_value": total_value
    })

@app.get("/inventory/movements", response_class=HTMLResponse)
async def inventory_movements(request: Request, 
                             start_date: Optional[str] = Query(None),
                             end_date: Optional[str] = Query(None),
                             product_id: Optional[str] = Query(None),
                             user: User = Depends(require_auth), 
                             db: Session = Depends(get_db)):
    
    query = db.query(StockMovement).join(Product)
    
    if start_date:
        start_datetime = datetime.strptime(start_date, '%Y-%m-%d')
        query = query.filter(StockMovement.movement_date >= start_datetime)
    if end_date:
        end_datetime = datetime.strptime(end_date, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
        query = query.filter(StockMovement.movement_date <= end_datetime)
    if product_id and product_id.strip():
        try:
            product_id_int = int(product_id)
            query = query.filter(StockMovement.product_id == product_id_int)
        except ValueError:
            pass  # Ignore invalid product_id values
    
    movements = query.order_by(StockMovement.movement_date.desc()).all()
    products = db.query(Product).all()
    
    return templates.TemplateResponse("inventory/movements.html", {
        "request": request,
        "user": user,
        "movements": movements,
        "products": products,
        "start_date": start_date,
        "end_date": end_date,
        "selected_product_id": int(product_id) if product_id and product_id.strip() and product_id.isdigit() else None
    })

# Profile Routes
@app.get("/profile", response_class=HTMLResponse)
async def user_profile(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    return templates.TemplateResponse("profile.html", {
        "request": request,
        "user": user
    })

@app.post("/profile")
async def update_profile(request: Request,
                        full_name: str = Form(...),
                        email: str = Form(""),
                        current_password: str = Form(""),
                        new_password: str = Form(""),
                        user: User = Depends(require_auth),
                        db: Session = Depends(get_db)):
    
    error = None
    success = None
    
    # Check if email is being changed and already exists
    if email and email != user.email:
        existing_email = db.query(User).filter(User.email == email, User.id != user.id).first()
        if existing_email:
            error = "البريد الإلكتروني موجود بالفعل"
    
    # If changing password, verify current password
    if new_password:
        if not current_password:
            error = "يجب إدخال كلمة المرور الحالية"
        elif not pwd_context.verify(current_password, user.hashed_password):
            error = "كلمة المرور الحالية غير صحيحة"
        elif len(new_password) < 6:
            error = "كلمة المرور الجديدة يجب أن تكون 6 أحرف على الأقل"
    
    if not error:
        # Update user data
        user.full_name = full_name
        if email:
            user.email = email
        if new_password:
            user.hashed_password = pwd_context.hash(new_password)
        
        db.commit()
        success = "تم تحديث الملف الشخصي بنجاح"
    
    return templates.TemplateResponse("profile.html", {
        "request": request,
        "user": user,
        "error": error,
        "success": success
    })

# Reports Routes
@app.get("/reports", response_class=HTMLResponse)
async def reports_dashboard(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    return templates.TemplateResponse("reports/dashboard.html", {
        "request": request,
        "user": user
    })

@app.get("/reports/inventory", response_class=HTMLResponse)
async def inventory_report(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    products = db.query(Product).all()
    
    # Calculate cumulative quantities for each product
    for product in products:
        # Calculate total inbound (positive movements)
        inbound_movements = db.query(func.sum(StockMovement.quantity)).filter(
            StockMovement.product_id == product.id,
            StockMovement.quantity > 0
        ).scalar() or 0
        
        # Calculate total outbound (negative movements, convert to positive for display)
        outbound_movements = db.query(func.sum(StockMovement.quantity)).filter(
            StockMovement.product_id == product.id,
            StockMovement.quantity < 0
        ).scalar() or 0
        outbound_movements = abs(outbound_movements)  # Convert to positive
        
        product.total_inbound = inbound_movements
        product.total_outbound = outbound_movements
    
    # Calculate total inventory value
    total_value = sum(p.current_stock * p.unit_cost for p in products)
    
    return templates.TemplateResponse("reports/inventory.html", {
        "request": request,
        "user": user,
        "products": products,
        "total_value": total_value
    })

@app.get("/reports/movements", response_class=HTMLResponse)
async def movements_report(request: Request, 
                          start_date: str = None,
                          end_date: str = None,
                          user: User = Depends(require_auth), 
                          db: Session = Depends(get_db)):
    
    query = db.query(StockMovement).join(Product)
    
    if start_date:
        query = query.filter(StockMovement.movement_date >= start_date)
    if end_date:
        query = query.filter(StockMovement.movement_date <= end_date)
    
    movements = query.order_by(StockMovement.movement_date.desc()).all()
    
    return templates.TemplateResponse("reports/movements.html", {
        "request": request,
        "user": user,
        "movements": movements,
        "start_date": start_date,
        "end_date": end_date
    })

@app.get("/reports/low-stock", response_class=HTMLResponse)
async def low_stock_report(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    low_stock_products = db.query(Product).filter(Product.current_stock <= Product.min_quantity).all()
    
    return templates.TemplateResponse("reports/low_stock.html", {
        "request": request,
        "user": user,
        "low_stock_products": low_stock_products
    })

@app.get("/reports/production", response_class=HTMLResponse)
async def production_report(request: Request, 
                           start_date: str = None,
                           end_date: str = None,
                           user: User = Depends(require_auth), 
                           db: Session = Depends(get_db)):
    
    query = db.query(ProductionOrder).join(Product)
    
    if start_date:
        query = query.filter(ProductionOrder.production_date >= start_date)
    if end_date:
        query = query.filter(ProductionOrder.production_date <= end_date)
    
    production_orders = query.order_by(ProductionOrder.production_date.desc()).all()
    
    # Calculate totals
    total_orders = len(production_orders)
    posted_orders = len([o for o in production_orders if o.is_posted])
    pending_orders = total_orders - posted_orders
    total_cost = sum(o.total_cost or 0 for o in production_orders if o.is_posted)
    
    return templates.TemplateResponse("reports/production.html", {
        "request": request,
        "user": user,
        "production_orders": production_orders,
        "total_orders": total_orders,
        "posted_orders": posted_orders,
        "pending_orders": pending_orders,
        "total_cost": total_cost,
        "start_date": start_date,
        "end_date": end_date
    })

@app.get("/reports/suppliers", response_class=HTMLResponse)
async def suppliers_report(request: Request, user: User = Depends(require_auth), db: Session = Depends(get_db)):
    # Get suppliers with purchase statistics
    suppliers = db.query(Supplier).all()
    
    supplier_stats = []
    for supplier in suppliers:
        purchases = db.query(PurchaseInvoice).filter(PurchaseInvoice.supplier_id == supplier.id).all()
        posted_purchases = [p for p in purchases if p.is_posted]
        
        total_purchases = len(purchases)
        total_value = sum(p.total_amount for p in posted_purchases)
        last_purchase = max([p.invoice_date for p in purchases]) if purchases else None
        
        supplier_stats.append({
            'supplier': supplier,
            'total_purchases': total_purchases,
            'total_value': total_value,
            'last_purchase': last_purchase
        })
    
    # Sort by total value descending
    supplier_stats.sort(key=lambda x: x['total_value'], reverse=True)
    
    return templates.TemplateResponse("reports/suppliers.html", {
        "request": request,
        "user": user,
        "supplier_stats": supplier_stats
    })

# Backup and Restore Functions
BACKUP_PASSWORD = "backup_admin_2024"  # كلمة مرور النسخ الاحتياطي

def create_backup(db: Session, password: str):
    """إنشاء نسخة احتياطية من قاعدة البيانات"""
    if password != BACKUP_PASSWORD:
        raise HTTPException(status_code=403, detail="كلمة مرور النسخ الاحتياطي غير صحيحة")
    
    backup_data = {
        "timestamp": datetime.now().isoformat(),
        "version": "1.0",
        "data": {}
    }
    
    # نسخ جميع البيانات
    backup_data["data"]["users"] = [
        {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "email": user.email,
            "hashed_password": user.hashed_password,
            "role": user.role,
            "is_active": user.is_active,
            "created_at": user.created_at.isoformat() if user.created_at else None
        }
        for user in db.query(User).all()
    ]
    
    backup_data["data"]["suppliers"] = [
        {
            "id": supplier.id,
            "name": supplier.name,
            "contact_person": supplier.contact_person,
            "phone": supplier.phone,
            "email": supplier.email,
            "address": supplier.address,
            "created_at": supplier.created_at.isoformat() if supplier.created_at else None
        }
        for supplier in db.query(Supplier).all()
    ]
    
    backup_data["data"]["products"] = [
        {
            "id": product.id,
            "name": product.name,
            "code": product.code,
            "description": product.description,
            "unit": product.unit,
            "unit_cost": product.unit_cost,
            "current_stock": product.current_stock,
            "min_quantity": product.min_quantity,
            "is_manufactured": product.is_manufactured,
            "created_at": product.created_at.isoformat() if product.created_at else None
        }
        for product in db.query(Product).all()
    ]
    
    backup_data["data"]["bom"] = [
        {
            "id": bom.id,
            "product_id": bom.product_id,
            "raw_material_id": bom.raw_material_id,
            "quantity": bom.quantity_required
        }
        for bom in db.query(BillOfMaterials).all()
    ]
    
    backup_data["data"]["purchase_invoices"] = [
        {
            "id": invoice.id,
            "invoice_number": invoice.invoice_number,
            "supplier_id": invoice.supplier_id,
            "total_amount": invoice.total_amount,
            "invoice_date": invoice.invoice_date.isoformat() if invoice.invoice_date else None,
            "is_posted": invoice.is_posted,
            "notes": invoice.notes,
            "created_at": invoice.created_at.isoformat() if invoice.created_at else None
        }
        for invoice in db.query(PurchaseInvoice).all()
    ]
    
    backup_data["data"]["purchase_invoice_items"] = [
        {
            "id": item.id,
            "invoice_id": item.invoice_id,
            "product_id": item.product_id,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
            "total_price": item.total_price
        }
        for item in db.query(PurchaseInvoiceItem).all()
    ]
    
    backup_data["data"]["issue_slips"] = [
        {
            "id": slip.id,
            "slip_number": slip.slip_number,
            "issue_date": slip.issue_date.isoformat() if slip.issue_date else None,
            "issued_to": slip.issued_to,
            "purpose": slip.purpose,
            "notes": slip.notes,
            "created_at": slip.created_at.isoformat() if slip.created_at else None
        }
        for slip in db.query(IssueSlip).all()
    ]
    
    backup_data["data"]["issue_slip_items"] = [
        {
            "id": item.id,
            "slip_id": item.slip_id,
            "product_id": item.product_id,
            "quantity": item.quantity
        }
        for item in db.query(IssueSlipItem).all()
    ]
    
    backup_data["data"]["production_orders"] = [
        {
            "id": order.id,
            "order_number": order.order_number,
            "product_id": order.product_id,
            "quantity": order.quantity,
            "status": order.status,
            "start_date": order.start_date.isoformat() if order.start_date else None,
            "end_date": order.end_date.isoformat() if order.end_date else None,
            "notes": order.notes,
            "created_at": order.created_at.isoformat() if order.created_at else None
        }
        for order in db.query(ProductionOrder).all()
    ]
    
    backup_data["data"]["stock_movements"] = [
        {
            "id": movement.id,
            "product_id": movement.product_id,
            "movement_type": movement.movement_type,
            "quantity": movement.quantity,
            "unit_cost": movement.unit_cost,
            "reference_id": movement.reference_id,
            "reference_type": movement.reference_type,
            "created_at": movement.created_at.isoformat() if movement.created_at else None
        }
        for movement in db.query(StockMovement).all()
    ]
    
    return backup_data

def restore_backup(db: Session, backup_data: dict, password: str):
    """استعادة النسخة الاحتياطية"""
    if password != BACKUP_PASSWORD:
        raise HTTPException(status_code=403, detail="كلمة مرور النسخ الاحتياطي غير صحيحة")
    
    # حذف جميع البيانات الحالية
    db.query(StockMovement).delete()
    db.query(ProductionOrder).delete()
    db.query(IssueSlipItem).delete()
    db.query(IssueSlip).delete()
    db.query(PurchaseInvoiceItem).delete()
    db.query(PurchaseInvoice).delete()
    db.query(BillOfMaterials).delete()
    db.query(Product).delete()
    db.query(Supplier).delete()
    db.query(User).delete()
    db.commit()
    
    # استعادة البيانات
    data = backup_data["data"]
    
    # المستخدمين
    for user_data in data.get("users", []):
        user = User(
            username=user_data["username"],
            full_name=user_data["full_name"],
            email=user_data["email"],
            hashed_password=user_data["hashed_password"],
            role=user_data["role"],
            is_active=user_data["is_active"],
            created_at=datetime.fromisoformat(user_data["created_at"]) if user_data["created_at"] else None
        )
        db.add(user)
    
    # الموردين
    for supplier_data in data.get("suppliers", []):
        supplier = Supplier(
            name=supplier_data["name"],
            contact_person=supplier_data["contact_person"],
            phone=supplier_data["phone"],
            email=supplier_data["email"],
            address=supplier_data["address"],
            created_at=datetime.fromisoformat(supplier_data["created_at"]) if supplier_data["created_at"] else None
        )
        db.add(supplier)
    
    # المنتجات
    for product_data in data.get("products", []):
        product = Product(
            name=product_data["name"],
            code=product_data["code"],
            description=product_data["description"],
            unit=product_data["unit"],
            unit_cost=product_data["unit_cost"],
            current_stock=product_data["current_stock"],
            min_quantity=product_data["min_quantity"],
            is_manufactured=product_data["is_manufactured"],
            created_at=datetime.fromisoformat(product_data["created_at"]) if product_data["created_at"] else None
        )
        db.add(product)
    
    db.commit()
    
    # BOM
    for bom_data in data.get("bom", []):
        bom = BillOfMaterials(
            product_id=bom_data["product_id"],
            raw_material_id=bom_data["raw_material_id"],
            quantity_required=bom_data["quantity"]
        )
        db.add(bom)
    
    # فواتير الشراء
    for invoice_data in data.get("purchase_invoices", []):
        invoice = PurchaseInvoice(
            invoice_number=invoice_data["invoice_number"],
            supplier_id=invoice_data["supplier_id"],
            total_amount=invoice_data["total_amount"],
            invoice_date=datetime.fromisoformat(invoice_data["invoice_date"]) if invoice_data["invoice_date"] else None,
            is_posted=invoice_data["is_posted"],
            notes=invoice_data["notes"],
            created_at=datetime.fromisoformat(invoice_data["created_at"]) if invoice_data["created_at"] else None
        )
        db.add(invoice)
    
    # أصناف فواتير الشراء
    for item_data in data.get("purchase_invoice_items", []):
        item = PurchaseInvoiceItem(
            invoice_id=item_data["invoice_id"],
            product_id=item_data["product_id"],
            quantity=item_data["quantity"],
            unit_price=item_data["unit_price"],
            total_price=item_data["total_price"]
        )
        db.add(item)
    
    # أذون الصرف
    for slip_data in data.get("issue_slips", []):
        slip = IssueSlip(
            slip_number=slip_data["slip_number"],
            issue_date=datetime.fromisoformat(slip_data["issue_date"]) if slip_data["issue_date"] else None,
            issued_to=slip_data["issued_to"],
            purpose=slip_data["purpose"],
            notes=slip_data["notes"],
            created_at=datetime.fromisoformat(slip_data["created_at"]) if slip_data["created_at"] else None
        )
        db.add(slip)
    
    # أصناف أذون الصرف
    for item_data in data.get("issue_slip_items", []):
        item = IssueSlipItem(
            slip_id=item_data["slip_id"],
            product_id=item_data["product_id"],
            quantity=item_data["quantity"]
        )
        db.add(item)
    
    # أوامر الإنتاج
    for order_data in data.get("production_orders", []):
        order = ProductionOrder(
            order_number=order_data["order_number"],
            product_id=order_data["product_id"],
            quantity=order_data["quantity"],
            status=order_data["status"],
            start_date=datetime.fromisoformat(order_data["start_date"]) if order_data["start_date"] else None,
            end_date=datetime.fromisoformat(order_data["end_date"]) if order_data["end_date"] else None,
            notes=order_data["notes"],
            created_at=datetime.fromisoformat(order_data["created_at"]) if order_data["created_at"] else None
        )
        db.add(order)
    
    # حركات المخزون
    for movement_data in data.get("stock_movements", []):
        movement = StockMovement(
            product_id=movement_data["product_id"],
            movement_type=movement_data["movement_type"],
            quantity=movement_data["quantity"],
            unit_cost=movement_data["unit_cost"],
            reference_id=movement_data["reference_id"],
            reference_type=movement_data["reference_type"],
            created_at=datetime.fromisoformat(movement_data["created_at"]) if movement_data["created_at"] else None
        )
        db.add(movement)
    
    db.commit()

# Admin System Management Routes
@app.get("/admin/system", response_class=HTMLResponse)
async def admin_system(request: Request, user: User = Depends(require_role(['admin'])), db: Session = Depends(get_db)):
    return templates.TemplateResponse("admin/system.html", {
        "request": request,
        "user": user
    })

@app.get("/admin/download/{filename}")
async def download_backup_file(filename: str, user: User = Depends(require_role(['admin']))):
    file_path = os.path.join(os.getcwd(), filename)
    if os.path.exists(file_path):
        # قراءة الملف كـ binary
        with open(file_path, 'rb') as f:
            file_content = f.read()
        
        from fastapi.responses import Response
        return Response(
            content=file_content,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Content-Type": "application/zip",
                "Content-Length": str(len(file_content)),
                "Accept-Ranges": "bytes"
            }
        )
    else:
        raise HTTPException(status_code=404, detail="الملف غير موجود")

@app.get("/admin/test-download")
async def test_download(user: User = Depends(require_role(['admin']))):
    # إنشاء ملف نصي بسيط للاختبار
    test_content = "هذا ملف اختبار للتحميل\nTest download file"
    
    from fastapi.responses import Response
    return Response(
        content=test_content.encode('utf-8'),
        media_type="text/plain",
        headers={
            "Content-Disposition": 'attachment; filename="test.txt"',
            "Content-Type": "text/plain; charset=utf-8"
        }
    )

@app.post("/admin/backup")
async def create_system_backup(request: Request, 
                              password: str = Form(...),
                              user: User = Depends(require_role(['admin'])), 
                              db: Session = Depends(get_db)):
    try:
        backup_data = create_backup(db, password)
        
        # حفظ الملف في مجلد المشروع
        filename = f"inventory_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
        file_path = os.path.join(os.getcwd(), filename)
        
        # إنشاء ملف ZIP
        with zipfile.ZipFile(file_path, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            backup_json = json.dumps(backup_data, ensure_ascii=False, indent=2)
            zip_file.writestr(f"backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json", backup_json)
        
        return templates.TemplateResponse("admin/system.html", {
            "request": request,
            "user": user,
            "success": f"تم إنشاء النسخة الاحتياطية بنجاح في: {filename}",
            "backup_file": filename
        })
        
    except HTTPException as e:
        return templates.TemplateResponse("admin/system.html", {
            "request": request,
            "user": user,
            "error": e.detail
        })

@app.post("/admin/restore")
async def restore_system_backup(request: Request,
                               backup_file: UploadFile = File(...),
                               password: str = Form(...),
                               user: User = Depends(require_role(['admin'])),
                               db: Session = Depends(get_db)):
    try:
        # قراءة محتوى الملف
        backup_content = await backup_file.read()
        
        # استخراج الملف من ZIP
        with zipfile.ZipFile(BytesIO(backup_content), 'r') as zip_file:
            json_files = [f for f in zip_file.namelist() if f.endswith('.json')]
            if not json_files:
                raise HTTPException(status_code=400, detail="ملف النسخة الاحتياطية غير صالح")
            
            backup_json = zip_file.read(json_files[0])
            backup_data = json.loads(backup_json)
        
        restore_backup(db, backup_data, password)
        
        return templates.TemplateResponse("admin/system.html", {
            "request": request,
            "user": user,
            "success": "تم استعادة النسخة الاحتياطية بنجاح"
        })
        
    except HTTPException as e:
        return templates.TemplateResponse("admin/system.html", {
            "request": request,
            "user": user,
            "error": e.detail
        })
    except Exception as e:
        return templates.TemplateResponse("admin/system.html", {
            "request": request,
            "user": user,
            "error": f"خطأ في استعادة النسخة الاحتياطية: {str(e)}"
        })

@app.post("/admin/reset")
async def reset_system_data(request: Request, 
                           password: str = Form(...),
                           user: User = Depends(require_role(['admin'])), 
                           db: Session = Depends(get_db)):
    try:
        # إنشاء نسخة احتياطية قبل المسح
        backup_data = create_backup(db, password)
        
        # إنشاء ملف ZIP للنسخة الاحتياطية
        zip_buffer = BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            backup_json = json.dumps(backup_data, ensure_ascii=False, indent=2)
            zip_file.writestr(f"backup_before_reset_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json", backup_json)
        
        zip_buffer.seek(0)
        zip_content = zip_buffer.getvalue()
        
        # حفظ النسخة الاحتياطية في مجلد المشروع قبل المسح
        filename = f"auto_backup_before_reset_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
        file_path = os.path.join(os.getcwd(), filename)
        
        # حفظ الملف
        with open(file_path, 'wb') as f:
            f.write(zip_content)
        
        # مسح جميع البيانات
        db.query(StockMovement).delete()
        db.query(ProductionOrder).delete()
        db.query(IssueSlipItem).delete()
        db.query(IssueSlip).delete()
        db.query(PurchaseInvoiceItem).delete()
        db.query(PurchaseInvoice).delete()
        db.query(BillOfMaterials).delete()
        db.query(Product).delete()
        db.query(Supplier).delete()
        
        # الاحتفاظ بالمدير فقط
        db.query(User).filter(User.role != 'admin').delete()
        db.commit()
        
        # إعادة تهيئة البيانات الافتراضية
        init_default_data(db)
        
        return templates.TemplateResponse("admin/system.html", {
            "request": request,
            "user": user,
            "success": f"تم مسح بيانات النظام بنجاح. تم حفظ نسخة احتياطية تلقائياً قبل المسح.",
            "backup_file": filename,
            "reset_completed": True
        })
        
    except HTTPException as e:
        return templates.TemplateResponse("admin/system.html", {
            "request": request,
            "user": user,
            "error": e.detail
        })

# Export Functions
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
import pandas as pd
from io import BytesIO
from fastapi.responses import StreamingResponse
import csv

def update_product_price(db: Session, product_id: int, new_price: float, user_id: int, reason: str = "purchase"):
    """Update product price and record price history"""
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        return False
    
    old_price = product.unit_cost
    
    # Only update if price is different
    if abs(old_price - new_price) > 0.001:  # Handle floating point precision
        # Record price history
        price_history = PriceHistory(
            product_id=product_id,
            old_price=old_price,
            new_price=new_price,
            change_reason=reason,
            user_id=user_id
        )
        db.add(price_history)
        
        # Update product price
        product.unit_cost = new_price
        db.commit()
        
        print(f"✅ Price updated for product {product.name}: {old_price} → {new_price}")
        return True
    
    return False

def create_default_data():
    """Create default admin user and clean test data"""
    db = SessionLocal()
    try:
        # Create default admin user
        admin_user = db.query(User).filter(User.username == "admin").first()
        if not admin_user:
            hashed_password = pwd_context.hash("admin123")
            admin_user = User(
                username="admin",
                full_name="مدير النظام",
                email="admin@system.com",
                hashed_password=hashed_password,
                role="admin"
            )
            db.add(admin_user)
            db.commit()
            print("✅ Default admin user created: admin / admin123")
        else:
            print("✅ Admin user already exists")
            
        # Remove test product if it exists
        test_product = db.query(Product).filter(Product.code == "TEST001").first()
        if test_product:
            db.delete(test_product)
            db.commit()
            print("✅ Test product removed: TEST001")
            
    except Exception as e:
        print(f"❌ Error managing default data: {e}")
        db.rollback()
    finally:
        db.close()

@app.get("/reports/inventory/export/pdf")
async def export_inventory_pdf(user: User = Depends(require_auth), db: Session = Depends(get_db)):
    products = db.query(Product).all()
    total_value = sum(p.current_stock * p.unit_cost for p in products)
    
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=72, leftMargin=72, topMargin=72, bottomMargin=18)
    
    # Build story
    story = []
    styles = getSampleStyleSheet()
    
    # Title
    title_style = ParagraphStyle('CustomTitle', parent=styles['Heading1'], alignment=1, fontSize=16)
    story.append(Paragraph("تقرير المخزون", title_style))
    story.append(Spacer(1, 12))
    
    # Summary
    summary_data = [
        ['إجمالي المنتجات', str(len(products))],
        ['القيمة الإجمالية', f"{total_value:.2f} ج.م"],
        ['منتجات أقل من الحد الأدنى', str(len([p for p in products if p.current_stock <= p.min_quantity]))]
    ]
    
    summary_table = Table(summary_data)
    summary_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.lightgrey),
        ('TEXTCOLOR', (0, 0), (-1, -1), colors.black),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 12),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 12),
        ('GRID', (0, 0), (-1, -1), 1, colors.black)
    ]))
    
    story.append(summary_table)
    story.append(Spacer(1, 12))
    
    # Products table
    if products:
        data = [['اسم المنتج', 'الكود', 'الكمية', 'الحد الأدنى', 'الوحدة', 'التكلفة', 'القيمة الإجمالية']]
        for product in products:
            data.append([
                product.name,
                product.code,
                str(product.current_stock),
                str(product.min_quantity),
                product.unit,
                f"{product.unit_cost:.2f}",
                f"{product.current_stock * product.unit_cost:.2f}"
            ])
        
        table = Table(data)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))
        
        story.append(table)
    
    doc.build(story)
    buffer.seek(0)
    
    return StreamingResponse(
        BytesIO(buffer.read()),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=inventory_report.pdf"}
    )

@app.get("/reports/inventory/export/excel")
async def export_inventory_excel(user: User = Depends(require_auth), db: Session = Depends(get_db)):
    products = db.query(Product).all()
    
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "تقرير المخزون"
    
    # Headers
    headers = ['اسم المنتج', 'الكود', 'الكمية الحالية', 'الحد الأدنى', 'وحدة القياس', 'تكلفة الوحدة', 'القيمة الإجمالية', 'الحالة']
    ws.append(headers)
    
    # Style headers
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(horizontal="center")
    
    # Add data
    for product in products:
        status = "أقل من الحد الأدنى" if product.current_stock <= product.min_quantity else "طبيعي"
        ws.append([
            product.name,
            product.code,
            product.current_stock,
            product.min_quantity,
            product.unit,
            product.unit_cost,
            product.current_stock * product.unit_cost,
            status
        ])
    
    # Auto-adjust column widths
    for column in ws.columns:
        max_length = 0
        column_letter = column[0].column_letter
        for cell in column:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 50)
        ws.column_dimensions[column_letter].width = adjusted_width
    
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    return StreamingResponse(
        BytesIO(buffer.read()),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=inventory_report.xlsx"}
    )

@app.get("/reports/low-stock/export/pdf")
async def export_low_stock_pdf(user: User = Depends(require_auth), db: Session = Depends(get_db)):
    low_stock_products = db.query(Product).filter(Product.current_stock <= Product.min_quantity).all()
    
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=72, leftMargin=72, topMargin=72, bottomMargin=18)
    
    story = []
    styles = getSampleStyleSheet()
    
    title_style = ParagraphStyle('CustomTitle', parent=styles['Heading1'], alignment=1, fontSize=16)
    story.append(Paragraph("تقرير المخزون المنخفض", title_style))
    story.append(Spacer(1, 12))
    
    if low_stock_products:
        data = [['اسم المنتج', 'الكود', 'الكمية الحالية', 'الحد الأدنى', 'الفرق', 'الحالة']]
        for product in low_stock_products:
            status = "نفد" if product.current_stock == 0 else "منخفض"
            data.append([
                product.name,
                product.code,
                str(product.current_stock),
                str(product.min_quantity),
                str(product.current_stock - product.min_quantity),
                status
            ])
        
        table = Table(data)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.red),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 10),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 1, colors.black)
        ]))
        
        story.append(table)
    else:
        story.append(Paragraph("جميع المنتجات بمستوى مخزون جيد", styles['Normal']))
    
    doc.build(story)
    buffer.seek(0)
    
    return StreamingResponse(
        BytesIO(buffer.read()),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=low_stock_report.pdf"}
    )

@app.get("/reports/low-stock/export/excel")
async def export_low_stock_excel(user: User = Depends(require_auth), db: Session = Depends(get_db)):
    low_stock_products = db.query(Product).filter(Product.current_stock <= Product.min_quantity).all()
    
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "تقرير المخزون المنخفض"
    
    headers = ['اسم المنتج', 'الكود', 'النوع', 'الكمية الحالية', 'الحد الأدنى', 'الفرق', 'تكلفة الوحدة', 'قيمة المخزون', 'الحالة']
    ws.append(headers)
    
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="DC3545", end_color="DC3545", fill_type="solid")
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(horizontal="center")
    
    for product in low_stock_products:
        product_type = "مصنع" if product.is_manufactured else "خامة"
        status = "نفد" if product.current_stock == 0 else "منخفض"
        ws.append([
            product.name,
            product.code,
            product_type,
            product.current_stock,
            product.min_quantity,
            product.current_stock - product.min_quantity,
            product.unit_cost,
            product.current_stock * product.unit_cost,
            status
        ])
    
    for column in ws.columns:
        max_length = 0
        column_letter = column[0].column_letter
        for cell in column:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 50)
        ws.column_dimensions[column_letter].width = adjusted_width
    
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    return StreamingResponse(
        BytesIO(buffer.read()),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=low_stock_report.xlsx"}
    )

@app.get("/reports/movements/export/excel")
async def export_movements_excel(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db)
):
    query = db.query(InventoryMovement).join(Product)
    
    if start_date:
        query = query.filter(InventoryMovement.movement_date >= start_date)
    if end_date:
        query = query.filter(InventoryMovement.movement_date <= end_date)
    
    movements = query.order_by(InventoryMovement.movement_date.desc()).all()
    
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "تقرير حركة المخزون"
    
    headers = ['التاريخ', 'المنتج', 'نوع الحركة', 'الكمية', 'تكلفة الوحدة', 'القيمة الإجمالية', 'المرجع']
    ws.append(headers)
    
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(horizontal="center")
    
    for movement in movements:
        movement_type_ar = {
            'purchase': 'مشتريات',
            'issue': 'صرف', 
            'production': 'إنتاج'
        }.get(movement.movement_type, movement.movement_type)
        
        ws.append([
            movement.movement_date.strftime('%Y-%m-%d %H:%M'),
            movement.product.name,
            movement_type_ar,
            movement.quantity,
            movement.unit_cost,
            movement.quantity * movement.unit_cost,
            f"{movement.reference_type} #{movement.reference_id}"
        ])
    
    for column in ws.columns:
        max_length = 0
        column_letter = column[0].column_letter
        for cell in column:
            try:
                if len(str(cell.value)) > max_length:
                    max_length = len(str(cell.value))
            except:
                pass
        adjusted_width = min(max_length + 2, 50)
        ws.column_dimensions[column_letter].width = adjusted_width
    
    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    return StreamingResponse(
        BytesIO(buffer.read()),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=movements_report.xlsx"}
    )

# API endpoint to get product data (price and unit)
@app.get("/api/products/{product_id}")
async def get_product_data(product_id: int, db: Session = Depends(get_db)):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="المنتج غير موجود")
    
    return {
        "id": product.id,
        "name": product.name,
        "code": product.code,
        "unit": product.unit,
        "unit_cost": product.unit_cost
    }

if __name__ == "__main__":
    Base.metadata.create_all(bind=engine)
    create_default_data()
    
    print("🚀 Starting Simple Inventory Management System...")
    print("📍 Access at: http://127.0.0.1:8000")
    print("👤 Default login: admin / admin123")
    
    uvicorn.run(app, host="127.0.0.1", port=8000)
