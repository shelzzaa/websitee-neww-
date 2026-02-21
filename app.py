from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from functools import wraps
from typing import Any

from flask import Flask, flash, g, redirect, render_template, request, session, url_for

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(BASE_DIR, "store.db")

app = Flask(__name__)
app.config["SECRET_KEY"] = "dev-change-me"


# ----------------------------
# Database helpers
# ----------------------------
def get_db() -> sqlite3.Connection:
    if "db" not in g:
        conn = sqlite3.connect(DATABASE)
        conn.row_factory = sqlite3.Row
        g.db = conn
    return g.db


@app.teardown_appcontext
def close_db(_: Any) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            is_admin INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            image TEXT,
            description TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            total_amount REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            description TEXT DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users (id)
        );
        """
    )
    db.commit()

    admin = db.execute("SELECT id FROM users WHERE email = ?", ("admin@store.com",)).fetchone()
    if not admin:
        db.execute(
            "INSERT INTO users(name, email, password, is_admin) VALUES (?, ?, ?, 1)",
            ("Admin", "admin@store.com", "admin123"),
        )

    count = db.execute("SELECT COUNT(*) AS c FROM products").fetchone()["c"]
    if count == 0:
        seed_products = [
            ("Classic Kurta", 1299, "https://images.unsplash.com/photo-1618677831708-0e7fda314b7f?w=800", "Elegant festive kurta with premium fabric."),
            ("Silk Saree", 2499, "https://images.unsplash.com/photo-1597983073493-88cd35cf93b0?w=800", "Traditional silk saree with rich border design."),
            ("Designer Lehenga", 4999, "https://images.unsplash.com/photo-1610030469983-98e550d6193c?w=800", "Wedding-ready lehenga with embroidery."),
        ]
        db.executemany(
            "INSERT INTO products(name, price, image, description) VALUES (?, ?, ?, ?)",
            seed_products,
        )
    db.commit()


# ----------------------------
# Auth and utility helpers
# ----------------------------
def current_user() -> sqlite3.Row | None:
    uid = session.get("user_id")
    if not uid:
        return None
    return get_db().execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user():
            flash("Please log in first.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user or not user["is_admin"]:
            flash("Admin access required.", "danger")
            return redirect(url_for("home"))
        return view(*args, **kwargs)

    return wrapped


def cart_items() -> list[dict[str, Any]]:
    cart = session.get("cart", {})
    if not cart:
        return []

    ids = [int(pid) for pid in cart.keys()]
    placeholders = ",".join("?" for _ in ids)
    products = get_db().execute(
        f"SELECT * FROM products WHERE id IN ({placeholders})", ids
    ).fetchall()

    items = []
    for product in products:
        qty = cart.get(str(product["id"]), 0)
        subtotal = qty * product["price"]
        items.append({"product": product, "qty": qty, "subtotal": subtotal})
    return items


@app.context_processor
def inject_globals() -> dict[str, Any]:
    user = current_user()
    cart = session.get("cart", {})
    return {
        "current_user": user,
        "cart_count": sum(cart.values()) if cart else 0,
    }


# ----------------------------
# Customer routes
# ----------------------------
@app.route("/")
def home():
    products = get_db().execute(
        "SELECT * FROM products ORDER BY id DESC LIMIT 6"
    ).fetchall()
    return render_template("home.html", products=products)


@app.route("/products")
def products():
    all_products = get_db().execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    return render_template("products.html", products=all_products)


@app.route("/products/<int:product_id>")
def product_detail(product_id: int):
    product = get_db().execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if not product:
        flash("Product not found.", "danger")
        return redirect(url_for("products"))
    return render_template("product_detail.html", product=product)


@app.route("/cart")
def cart():
    items = cart_items()
    total = sum(item["subtotal"] for item in items)
    return render_template("cart.html", items=items, total=total)


@app.route("/cart/add/<int:product_id>", methods=["POST"])
def add_to_cart(product_id: int):
    product = get_db().execute("SELECT id FROM products WHERE id = ?", (product_id,)).fetchone()
    if not product:
        flash("Invalid product.", "danger")
        return redirect(url_for("products"))

    cart_data = session.get("cart", {})
    key = str(product_id)
    cart_data[key] = cart_data.get(key, 0) + 1
    session["cart"] = cart_data
    flash("Product added to cart.", "success")
    return redirect(request.referrer or url_for("products"))


@app.route("/cart/remove/<int:product_id>", methods=["POST"])
def remove_from_cart(product_id: int):
    cart_data = session.get("cart", {})
    cart_data.pop(str(product_id), None)
    session["cart"] = cart_data
    flash("Item removed from cart.", "info")
    return redirect(url_for("cart"))


@app.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    items = cart_items()
    total = sum(item["subtotal"] for item in items)
    if not items:
        flash("Your cart is empty.", "warning")
        return redirect(url_for("products"))

    if request.method == "POST":
        order_payload = [
            {
                "product_id": item["product"]["id"],
                "name": item["product"]["name"],
                "qty": item["qty"],
                "price": item["product"]["price"],
            }
            for item in items
        ]
        db = get_db()
        db.execute(
            "INSERT INTO orders(user_id, total_amount, status, description, created_at) VALUES (?, ?, ?, ?, ?)",
            (
                current_user()["id"],
                total,
                "Placed",
                json.dumps(order_payload),
                datetime.utcnow().isoformat(),
            ),
        )
        db.commit()
        session["cart"] = {}
        flash("Order placed successfully!", "success")
        return redirect(url_for("my_orders"))

    return render_template("checkout.html", items=items, total=total)


@app.route("/orders")
@login_required
def my_orders():
    orders = get_db().execute(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC", (current_user()["id"],)
    ).fetchall()
    return render_template("orders.html", orders=orders)


# ----------------------------
# Authentication
# ----------------------------
@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        if not name or not email or not password:
            flash("All fields are required.", "danger")
            return redirect(url_for("signup"))
        db = get_db()
        try:
            db.execute(
                "INSERT INTO users(name, email, password) VALUES (?, ?, ?)",
                (name, email, password),
            )
            db.commit()
        except sqlite3.IntegrityError:
            flash("Email already registered.", "warning")
            return redirect(url_for("signup"))
        flash("Account created. Please login.", "success")
        return redirect(url_for("login"))
    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        user = get_db().execute(
            "SELECT * FROM users WHERE email = ? AND password = ?", (email, password)
        ).fetchone()
        if not user:
            flash("Invalid email or password.", "danger")
            return redirect(url_for("login"))
        session["user_id"] = user["id"]
        flash("Welcome back!", "success")
        return redirect(url_for("home"))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully.", "info")
    return redirect(url_for("home"))


# ----------------------------
# Admin panel
# ----------------------------
@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()
    stats = {
        "products": db.execute("SELECT COUNT(*) AS c FROM products").fetchone()["c"],
        "orders": db.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"],
        "users": db.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"],
        "sales": db.execute("SELECT IFNULL(SUM(total_amount), 0) AS s FROM orders").fetchone()["s"],
    }
    recent_orders = db.execute(
        "SELECT o.*, u.name AS customer FROM orders o JOIN users u ON o.user_id = u.id ORDER BY o.id DESC LIMIT 10"
    ).fetchall()
    return render_template("admin/dashboard.html", stats=stats, orders=recent_orders)


@app.route("/admin/products", methods=["GET", "POST"])
@admin_required
def admin_products():
    db = get_db()
    if request.method == "POST":
        db.execute(
            "INSERT INTO products(name, price, image, description) VALUES (?, ?, ?, ?)",
            (
                request.form["name"],
                float(request.form["price"]),
                request.form.get("image", ""),
                request.form.get("description", ""),
            ),
        )
        db.commit()
        flash("Product added.", "success")
        return redirect(url_for("admin_products"))

    products = db.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
    return render_template("admin/products.html", products=products)


@app.route("/admin/products/<int:product_id>/edit", methods=["GET", "POST"])
@admin_required
def admin_edit_product(product_id: int):
    db = get_db()
    product = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if not product:
        flash("Product not found.", "danger")
        return redirect(url_for("admin_products"))

    if request.method == "POST":
        db.execute(
            "UPDATE products SET name = ?, price = ?, image = ?, description = ? WHERE id = ?",
            (
                request.form["name"],
                float(request.form["price"]),
                request.form.get("image", ""),
                request.form.get("description", ""),
                product_id,
            ),
        )
        db.commit()
        flash("Product updated.", "success")
        return redirect(url_for("admin_products"))
    return render_template("admin/edit_product.html", product=product)


@app.route("/admin/products/<int:product_id>/delete", methods=["POST"])
@admin_required
def admin_delete_product(product_id: int):
    db = get_db()
    db.execute("DELETE FROM products WHERE id = ?", (product_id,))
    db.commit()
    flash("Product deleted.", "info")
    return redirect(url_for("admin_products"))


@app.route("/admin/orders", methods=["GET", "POST"])
@admin_required
def admin_orders():
    db = get_db()
    if request.method == "POST":
        order_id = int(request.form["order_id"])
        status = request.form["status"]
        db.execute("UPDATE orders SET status = ? WHERE id = ?", (status, order_id))
        db.commit()
        flash("Order status updated.", "success")
        return redirect(url_for("admin_orders"))

    orders = db.execute(
        "SELECT o.*, u.name AS customer, u.email FROM orders o JOIN users u ON o.user_id = u.id ORDER BY o.id DESC"
    ).fetchall()
    return render_template("admin/orders.html", orders=orders)


@app.route("/admin/users")
@admin_required
def admin_users():
    users = get_db().execute(
        "SELECT id, name, email, is_admin FROM users ORDER BY id DESC"
    ).fetchall()
    return render_template("admin/users.html", users=users)


@app.route("/admin/reports")
@admin_required
def admin_reports():
    db = get_db()
    summary = db.execute(
        "SELECT status, COUNT(*) AS count, SUM(total_amount) AS amount FROM orders GROUP BY status"
    ).fetchall()
    return render_template("admin/reports.html", summary=summary)


if __name__ == "__main__":
    with app.app_context():
        init_db()
    app.run(debug=True, host="0.0.0.0", port=5000)
