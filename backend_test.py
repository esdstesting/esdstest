import requests
import sys
import json
from datetime import datetime

class ShoppingCartAPITester:
    def __init__(self, base_url="https://quickshop-22.preview.emergentagent.com"):
        self.base_url = base_url
        self.api_url = f"{base_url}/api"
        self.user_token = None
        self.admin_token = None
        self.tests_run = 0
        self.tests_passed = 0
        self.test_user_id = None
        self.sample_product_id = None

    def run_test(self, name, method, endpoint, expected_status, data=None, headers=None, params=None):
        """Run a single API test"""
        url = f"{self.api_url}/{endpoint}"
        if headers is None:
            headers = {'Content-Type': 'application/json'}

        self.tests_run += 1
        print(f"\n🔍 Testing {name}...")
        print(f"   URL: {url}")
        
        try:
            if method == 'GET':
                response = requests.get(url, headers=headers, params=params)
            elif method == 'POST':
                response = requests.post(url, json=data, headers=headers, params=params)
            elif method == 'PUT':
                response = requests.put(url, json=data, headers=headers, params=params)
            elif method == 'DELETE':
                response = requests.delete(url, headers=headers, params=params)

            success = response.status_code == expected_status
            if success:
                self.tests_passed += 1
                print(f"✅ Passed - Status: {response.status_code}")
                try:
                    response_data = response.json()
                    if isinstance(response_data, dict) and len(str(response_data)) < 500:
                        print(f"   Response: {response_data}")
                    elif isinstance(response_data, list):
                        print(f"   Response: List with {len(response_data)} items")
                except:
                    print(f"   Response: {response.text[:200]}...")
            else:
                print(f"❌ Failed - Expected {expected_status}, got {response.status_code}")
                print(f"   Response: {response.text[:200]}...")

            return success, response.json() if response.text and response.status_code < 500 else {}

        except Exception as e:
            print(f"❌ Failed - Error: {str(e)}")
            return False, {}

    def test_init_data(self):
        """Test sample data initialization"""
        success, response = self.run_test(
            "Initialize Sample Data",
            "POST",
            "init-data",
            200
        )
        return success

    def test_get_products_before_init(self):
        """Test getting products before initialization"""
        success, response = self.run_test(
            "Get Products (Before Init)",
            "GET",
            "products",
            200
        )
        if success and isinstance(response, list):
            print(f"   Found {len(response)} products")
        return success

    def test_get_products_after_init(self):
        """Test getting products after initialization"""
        success, response = self.run_test(
            "Get Products (After Init)",
            "GET",
            "products",
            200
        )
        if success and isinstance(response, list) and len(response) >= 5:
            print(f"   Found {len(response)} products (expected 5+)")
            self.sample_product_id = response[0]['id']
            print(f"   Sample product ID: {self.sample_product_id}")
            return True
        elif success:
            print(f"   Found {len(response)} products (expected 5+)")
            return False
        return success

    def test_user_registration(self):
        """Test user registration"""
        timestamp = datetime.now().strftime('%H%M%S')
        user_data = {
            "name": f"Test User {timestamp}",
            "email": f"testuser{timestamp}@example.com",
            "password": "testpass123"
        }
        
        success, response = self.run_test(
            "User Registration",
            "POST",
            "register",
            200,
            data=user_data
        )
        
        if success and 'access_token' in response:
            self.user_token = response['access_token']
            self.test_user_id = response['user']['id']
            print(f"   User registered with ID: {self.test_user_id}")
            return True
        return success

    def test_user_login(self):
        """Test user login with registered user"""
        if not self.test_user_id:
            print("   Skipping - No test user created")
            return False
            
        timestamp = datetime.now().strftime('%H%M%S')
        login_data = {
            "email": f"testuser{timestamp}@example.com",
            "password": "testpass123"
        }
        
        success, response = self.run_test(
            "User Login",
            "POST",
            "login",
            200,
            data=login_data
        )
        
        if success and 'access_token' in response:
            self.user_token = response['access_token']
            return True
        return success

    def test_admin_login(self):
        """Test admin login"""
        admin_data = {
            "email": "admin@shop.com",
            "password": "admin123"
        }
        
        success, response = self.run_test(
            "Admin Login",
            "POST",
            "login",
            200,
            data=admin_data
        )
        
        if success and 'access_token' in response:
            self.admin_token = response['access_token']
            print(f"   Admin logged in successfully")
            return True
        return success

    def test_me_endpoint(self):
        """Test the new /api/me endpoint for current user info"""
        if not self.user_token:
            print("   Skipping - No user token")
            return False

        headers = {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {self.user_token}'
        }

        success, response = self.run_test(
            "Get Current User Info (/api/me)",
            "GET",
            "me",
            200,
            headers=headers
        )
        
        if success and 'id' in response:
            print(f"   Current user ID: {response['id']}")
            print(f"   Current user name: {response.get('name', 'N/A')}")
            print(f"   Is admin: {response.get('is_admin', False)}")
            return True
        return success

    def test_protected_endpoint_without_token(self):
        """Test accessing protected endpoint without token"""
        success, response = self.run_test(
            "Cart Access (No Token)",
            "GET",
            "cart",
            401
        )
        return success

    def test_cart_operations(self):
        """Test cart operations"""
        if not self.user_token or not self.sample_product_id:
            print("   Skipping - No user token or product ID")
            return False

        headers = {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {self.user_token}'
        }

        # Test getting empty cart
        success1, _ = self.run_test(
            "Get Empty Cart",
            "GET",
            "cart",
            200,
            headers=headers
        )

        # Test adding item to cart
        cart_item = {
            "product_id": self.sample_product_id,
            "quantity": 2
        }
        
        success2, _ = self.run_test(
            "Add Item to Cart",
            "POST",
            "cart",
            200,
            data=cart_item,
            headers=headers
        )

        # Test getting cart with items
        success3, response = self.run_test(
            "Get Cart with Items",
            "GET",
            "cart",
            200,
            headers=headers
        )

        return success1 and success2 and success3

    def test_order_creation(self):
        """Test order creation"""
        if not self.user_token:
            print("   Skipping - No user token")
            return False

        headers = {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {self.user_token}'
        }

        success, response = self.run_test(
            "Create Order",
            "POST",
            "orders",
            200,
            headers=headers
        )
        
        return success

    def test_get_user_orders(self):
        """Test getting user orders"""
        if not self.user_token:
            print("   Skipping - No user token")
            return False

        headers = {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {self.user_token}'
        }

        success, response = self.run_test(
            "Get User Orders",
            "GET",
            "orders",
            200,
            headers=headers
        )
        
        return success

    def test_admin_operations(self):
        """Test admin operations"""
        if not self.admin_token:
            print("   Skipping - No admin token")
            return False

        headers = {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {self.admin_token}'
        }

        # Test getting all orders (admin)
        success1, _ = self.run_test(
            "Get All Orders (Admin)",
            "GET",
            "admin/orders",
            200,
            headers=headers
        )

        # Test creating a product (admin)
        new_product = {
            "name": "Test Product",
            "description": "A test product created by admin",
            "price": 99.99,
            "stock": 50
        }
        
        success2, response = self.run_test(
            "Create Product (Admin)",
            "POST",
            "products",
            200,
            data=new_product,
            headers=headers
        )

        created_product_id = None
        if success2 and 'id' in response:
            created_product_id = response['id']

        # Test deleting the created product
        success3 = True
        if created_product_id:
            success3, _ = self.run_test(
                "Delete Product (Admin)",
                "DELETE",
                f"products/{created_product_id}",
                200,
                headers=headers
            )

        return success1 and success2 and success3

    def test_search_products(self):
        """Test product search functionality"""
        success, response = self.run_test(
            "Search Products",
            "GET",
            "products",
            200,
            params={"search": "laptop"}
        )
        
        if success and isinstance(response, list):
            print(f"   Search returned {len(response)} products")
        
        return success

def main():
    print("🚀 Starting Shopping Cart API Tests")
    print("=" * 50)
    
    tester = ShoppingCartAPITester()
    
    # Test sequence
    tests = [
        ("Initialize Data", tester.test_init_data),
        ("Get Products (Before)", tester.test_get_products_before_init),
        ("Get Products (After)", tester.test_get_products_after_init),
        ("User Registration", tester.test_user_registration),
        ("User Login", tester.test_user_login),
        ("Get Current User Info (/api/me)", tester.test_me_endpoint),
        ("Admin Login", tester.test_admin_login),
        ("Protected Access (No Token)", tester.test_protected_endpoint_without_token),
        ("Cart Operations", tester.test_cart_operations),
        ("Order Creation", tester.test_order_creation),
        ("Get User Orders", tester.test_get_user_orders),
        ("Admin Operations", tester.test_admin_operations),
        ("Search Products", tester.test_search_products),
    ]
    
    for test_name, test_func in tests:
        print(f"\n{'='*20} {test_name} {'='*20}")
        try:
            test_func()
        except Exception as e:
            print(f"❌ Test failed with exception: {str(e)}")
    
    # Print final results
    print(f"\n{'='*50}")
    print(f"📊 Final Results:")
    print(f"   Tests Run: {tester.tests_run}")
    print(f"   Tests Passed: {tester.tests_passed}")
    print(f"   Success Rate: {(tester.tests_passed/tester.tests_run*100):.1f}%")
    
    if tester.tests_passed == tester.tests_run:
        print("🎉 All tests passed!")
        return 0
    else:
        print(f"⚠️  {tester.tests_run - tester.tests_passed} tests failed")
        return 1

if __name__ == "__main__":
    sys.exit(main())