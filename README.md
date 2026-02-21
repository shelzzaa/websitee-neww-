# Shree Jii Clothing - Single Vendor Store

A complete single-vendor eCommerce website with customer side + admin panel.

## Features

### Customer Side
- Home page
- Product listing
- Product details page
- Add to cart
- Checkout system
- User login/signup
- Order tracking

### Admin Panel
- Add / edit / delete products
- Manage orders and update status
- Manage users
- View sales reports

## Database Tables
- `users`: `id`, `name`, `email`, `password`, `is_admin`
- `products`: `id`, `name`, `price`, `image`, `description`
- `orders`: `id`, `user_id`, `total_amount`, `status`, `description`, `created_at`

## Run
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open: `http://localhost:5000`

## Default Admin Login
- Email: `admin@store.com`
- Password: `admin123`
