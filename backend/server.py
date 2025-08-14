from fastapi import FastAPI, APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os
import logging
from pathlib import Path
from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional
import uuid
from datetime import datetime, timedelta
import hashlib
import jwt
from passlib.context import CryptContext

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Create the main app without a prefix
app = FastAPI()

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# Security
security = HTTPBearer()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
SECRET_KEY = "your-secret-key-here"  # In production, use environment variable
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

# Password hashing
def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise HTTPException(status_code=401, detail="Could not validate credentials")
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Could not validate credentials")
    
    user = await db.users.find_one({"id": user_id})
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    
    # Clean ObjectId
    if "_id" in user:
        del user["_id"]
    
    return user  # Return as dict instead of Pydantic model

async def get_current_admin(current_user: dict = Depends(get_current_user)):
    if not current_user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user

# Models
class User(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    email: EmailStr
    password: str
    is_admin: bool = False
    created_at: datetime = Field(default_factory=datetime.utcnow)

class UserCreate(BaseModel):
    name: str
    email: EmailStr
    password: str
    is_admin: bool = False

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class UserResponse(BaseModel):
    id: str
    name: str
    email: str
    is_admin: bool

class Product(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    description: str
    price: float
    image: str = "https://via.placeholder.com/400x300"
    stock: int = 100
    created_at: datetime = Field(default_factory=datetime.utcnow)

class ProductCreate(BaseModel):
    name: str
    description: str
    price: float
    image: Optional[str] = "https://via.placeholder.com/400x300"
    stock: int = 100

class CartItem(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    product_id: str
    quantity: int
    created_at: datetime = Field(default_factory=datetime.utcnow)

class CartItemCreate(BaseModel):
    product_id: str
    quantity: int

class Order(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str
    total: float
    status: str = "pending"  # pending, shipped, delivered
    order_date: datetime = Field(default_factory=datetime.utcnow)

class OrderItem(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    order_id: str
    product_id: str
    quantity: int
    price: float

class OrderCreate(BaseModel):
    items: List[CartItemCreate]

class Token(BaseModel):
    access_token: str
    token_type: str
    user: UserResponse

# Authentication endpoints
@api_router.post("/register", response_model=Token)
async def register(user_data: UserCreate):
    # Check if user already exists
    existing_user = await db.users.find_one({"email": user_data.email})
    if existing_user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    # Hash password and create user
    hashed_password = hash_password(user_data.password)
    user = User(**user_data.dict())
    user.password = hashed_password
    
    await db.users.insert_one(user.dict())
    
    # Create access token
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.id}, expires_delta=access_token_expires
    )
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": UserResponse(**user.dict())
    }

@api_router.post("/login", response_model=Token)
async def login(user_credentials: UserLogin):
    user = await db.users.find_one({"email": user_credentials.email})
    if not user or not verify_password(user_credentials.password, user["password"]):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    
    access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user["id"]}, expires_delta=access_token_expires
    )
    
    # Clean ObjectId
    if "_id" in user:
        del user["_id"]
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": UserResponse(**user)
    }

@api_router.get("/me", response_model=UserResponse)
async def get_current_user_info(current_user: dict = Depends(get_current_user)):
    return UserResponse(**current_user)

# Product endpoints
@api_router.get("/products", response_model=List[Product])
async def get_products(search: Optional[str] = None):
    if search:
        products = await db.products.find({
            "$or": [
                {"name": {"$regex": search, "$options": "i"}},
                {"description": {"$regex": search, "$options": "i"}}
            ]
        }).to_list(1000)
    else:
        products = await db.products.find().to_list(1000)
    
    # Clean ObjectIds
    clean_products = []
    for product in products:
        if "_id" in product:
            del product["_id"]
        clean_products.append(Product(**product))
    
    return clean_products

@api_router.get("/products/{product_id}", response_model=Product)
async def get_product(product_id: str):
    product = await db.products.find_one({"id": product_id})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    
    # Clean ObjectId
    if "_id" in product:
        del product["_id"]
    
    return Product(**product)

@api_router.post("/products", response_model=Product)
async def create_product(product_data: ProductCreate, current_user: dict = Depends(get_current_user)):
    if not current_user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin access required")
    
    product = Product(**product_data.dict())
    await db.products.insert_one(product.dict())
    return product

@api_router.put("/products/{product_id}", response_model=Product)
async def update_product(product_id: str, product_data: ProductCreate, current_user: dict = Depends(get_current_user)):
    if not current_user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin access required")
    
    product = await db.products.find_one({"id": product_id})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    
    updated_product = Product(id=product_id, **product_data.dict())
    await db.products.replace_one({"id": product_id}, updated_product.dict())
    return updated_product

@api_router.delete("/products/{product_id}")
async def delete_product(product_id: str, current_user: dict = Depends(get_current_user)):
    if not current_user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin access required")
    
    result = await db.products.delete_one({"id": product_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Product not found")
    return {"message": "Product deleted successfully"}

# Cart endpoints
@api_router.get("/cart")
async def get_cart(current_user: dict = Depends(get_current_user)):
    cart_items = await db.cart_items.find({"user_id": current_user["id"]}).to_list(1000)
    
    # Get product details for each cart item
    cart_with_products = []
    for item in cart_items:
        # Convert ObjectId to string if present
        if "_id" in item:
            del item["_id"]
        
        product = await db.products.find_one({"id": item["product_id"]})
        if product:
            # Convert ObjectId to string if present
            if "_id" in product:
                del product["_id"]
            
            cart_with_products.append({
                **item,
                "product": product  # Return as dict instead of Pydantic model
            })
    
    return cart_with_products

@api_router.post("/cart")
async def add_to_cart(cart_item: CartItemCreate, current_user: dict = Depends(get_current_user)):
    # Check if product exists
    product = await db.products.find_one({"id": cart_item.product_id})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    
    # Check if item already in cart
    existing_item = await db.cart_items.find_one({
        "user_id": current_user["id"],
        "product_id": cart_item.product_id
    })
    
    if existing_item:
        # Update quantity
        new_quantity = existing_item["quantity"] + cart_item.quantity
        await db.cart_items.update_one(
            {"user_id": current_user["id"], "product_id": cart_item.product_id},
            {"$set": {"quantity": new_quantity}}
        )
    else:
        # Add new item
        new_cart_item = CartItem(
            user_id=current_user["id"],
            product_id=cart_item.product_id,
            quantity=cart_item.quantity
        )
        await db.cart_items.insert_one(new_cart_item.dict())
    
    return {"message": "Item added to cart"}

@api_router.put("/cart/{product_id}")
async def update_cart_item(product_id: str, quantity: int, current_user: dict = Depends(get_current_user)):
    if quantity <= 0:
        await db.cart_items.delete_one({"user_id": current_user["id"], "product_id": product_id})
    else:
        await db.cart_items.update_one(
            {"user_id": current_user["id"], "product_id": product_id},
            {"$set": {"quantity": quantity}}
        )
    return {"message": "Cart updated"}

@api_router.delete("/cart/{product_id}")
async def remove_from_cart(product_id: str, current_user: dict = Depends(get_current_user)):
    result = await db.cart_items.delete_one({"user_id": current_user["id"], "product_id": product_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Item not found in cart")
    return {"message": "Item removed from cart"}

# Order endpoints
@api_router.post("/orders")
async def create_order(current_user: dict = Depends(get_current_user)):
    # Get cart items
    cart_items = await db.cart_items.find({"user_id": current_user["id"]}).to_list(1000)
    if not cart_items:
        raise HTTPException(status_code=400, detail="Cart is empty")
    
    # Calculate total and create order
    total = 0
    order = Order(user_id=current_user["id"], total=0)
    await db.orders.insert_one(order.dict())
    
    # Create order items
    for cart_item in cart_items:
        product = await db.products.find_one({"id": cart_item["product_id"]})
        if product:
            order_item = OrderItem(
                order_id=order.id,
                product_id=cart_item["product_id"],
                quantity=cart_item["quantity"],
                price=product["price"]
            )
            total += product["price"] * cart_item["quantity"]
            await db.order_items.insert_one(order_item.dict())
    
    # Update order total
    await db.orders.update_one({"id": order.id}, {"$set": {"total": total}})
    
    # Clear cart
    await db.cart_items.delete_many({"user_id": current_user["id"]})
    
    return {"message": "Order created successfully", "order_id": order.id}

@api_router.get("/orders")
async def get_user_orders(current_user: dict = Depends(get_current_user)):
    orders = await db.orders.find({"user_id": current_user["id"]}).to_list(1000)
    
    # Get order items for each order
    orders_with_items = []
    for order in orders:
        # Clean ObjectId
        if "_id" in order:
            del order["_id"]
            
        order_items = await db.order_items.find({"order_id": order["id"]}).to_list(1000)
        order_items_with_products = []
        
        for item in order_items:
            # Clean ObjectId
            if "_id" in item:
                del item["_id"]
                
            product = await db.products.find_one({"id": item["product_id"]})
            if product:
                # Clean ObjectId
                if "_id" in product:
                    del product["_id"]
                    
                order_items_with_products.append({
                    **item,
                    "product": product  # Return as dict instead of Pydantic model
                })
        
        orders_with_items.append({
            **order,
            "items": order_items_with_products
        })
    
    return orders_with_items

# Admin endpoints
@api_router.get("/admin/orders")
async def get_all_orders(current_user: dict = Depends(get_current_user)):
    if not current_user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin access required")
    
    orders = await db.orders.find().to_list(1000)
    
    # Get order details with user info
    orders_with_details = []
    for order in orders:
        # Clean ObjectId
        if "_id" in order:
            del order["_id"]
            
        user = await db.users.find_one({"id": order["user_id"]})
        order_items = await db.order_items.find({"order_id": order["id"]}).to_list(1000)
        
        order_items_with_products = []
        for item in order_items:
            # Clean ObjectId
            if "_id" in item:
                del item["_id"]
                
            product = await db.products.find_one({"id": item["product_id"]})
            if product:
                # Clean ObjectId
                if "_id" in product:
                    del product["_id"]
                    
                order_items_with_products.append({
                    **item,
                    "product": product  # Return as dict instead of Pydantic model
                })
        
        # Clean user ObjectId
        user_data = None
        if user:
            if "_id" in user:
                del user["_id"]
            user_data = {
                "id": user["id"],
                "name": user["name"],
                "email": user["email"],
                "is_admin": user["is_admin"]
            }
        
        orders_with_details.append({
            **order,
            "user": user_data,
            "items": order_items_with_products
        })
    
    return orders_with_details

@api_router.put("/admin/orders/{order_id}/status")
async def update_order_status(order_id: str, status: str, current_user: dict = Depends(get_current_user)):
    if not current_user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin access required")
    
    if status not in ["pending", "shipped", "delivered"]:
        raise HTTPException(status_code=400, detail="Invalid status")
    
    result = await db.orders.update_one({"id": order_id}, {"$set": {"status": status}})
    if result.modified_count == 0:
        raise HTTPException(status_code=404, detail="Order not found")
    
    return {"message": "Order status updated"}

# Initialize sample data
@api_router.post("/init-data")
async def initialize_data():
    # Check if data already exists
    admin_count = await db.users.count_documents({"is_admin": True})
    if admin_count > 0:
        return {"message": "Data already initialized"}
    
    # Create admin user
    admin = User(
        name="Admin",
        email="admin@shop.com",
        password=hash_password("admin123"),
        is_admin=True
    )
    await db.users.insert_one(admin.dict())
    
    # Create sample products
    sample_products = [
        Product(name="Wireless Headphones", description="High-quality wireless headphones with noise cancellation", price=199.99),
        Product(name="Smartphone", description="Latest smartphone with advanced camera features", price=699.99),
        Product(name="Laptop", description="Powerful laptop for work and gaming", price=1299.99),
        Product(name="Smart Watch", description="Fitness tracker with heart rate monitoring", price=299.99),
        Product(name="Bluetooth Speaker", description="Portable speaker with excellent sound quality", price=89.99)
    ]
    
    for product in sample_products:
        await db.products.insert_one(product.dict())
    
    return {"message": "Sample data initialized successfully"}

# Include the router in the main app
app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()