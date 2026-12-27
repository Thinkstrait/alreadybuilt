commit: bda7b78ccb28ca904377d2a5d7d589b5024afb2d

**How it works.** Plain PHP with mysqli, no framework, no build, no router: one file per page or action in the root, admin files in `Admin/`. HTML, CSS and JS are inside the PHP files. Bootstrap, jQuery and Font Awesome come from CDNs. Schema and sample data are in `restaurant.sql`; there are no migrations, so change that file (and run the same `ALTER` on an existing database).

**Customer pages**
- `index.php`: hero, category tiles, popular dishes (`is_popular=1`), about, reservation form (`#Reservation`, posts to `reservations.php`), testimonials (`#review`, fixed text)
- `menu.php`: dishes by category; its JS posts to `action.php` to add to the cart, `GET action.php?cartItem=cart_item` returns the count
- `cart.php` → `update_cart_quantity.php`, `delete_cart_item.php` → POST `order_review.php` (address, phone, `payment_mode`) → `process_order.php` (transaction) → `order_confirm.php?order_id=`
- `orders.php` with `fetch_orders.php` (JSON per status tab), `cancel_order.php`, `submit_reviews.php`; `profile.php`
- `login.php` → `dblogin.php`, `register.php` → `dbregister.php`, `logout.php`
- Header: `navbar.php` for guests, `nav-logged.php` after login; `footer.html`.

**Admin pages** (`Admin/`)
- `Admin/index.php` dashboard; `Admin/admin_menu.php` with `add_item.php`, `edit_item.php`, `delete_item.php`, `add_category.php`, `delete_category.php`, `update_popular_status.php`
- `Admin/admin_orders.php`, `Admin/view_order.php` with `update_order_status.php`, `update_payment_status.php`
- `Admin/reservations.php` (add, edit, delete, `update_status.php`), `Admin/reviews.php`, `Admin/users.php`, `Admin/staffs.php`, `Admin/profile.php`

**Data** (linked by name and email, not by id)
- `users(email PK, firstName, lastName, contact, password, profile_image)`; `staff(id, …, role, password)`, role superadmin, admin, delivery boy or waiter
- `menucategory(catId, catName)`; `menuitem(itemId, itemName, catName, price, status Available|Unavailable, description, image, updatedDate, is_popular)`
- `cart(id, itemName, price, image, quantity, catName, email, total_price)`
- `orders(order_id, email, firstName, lastName, phone, address, pmode Cash|Card|Takeaway, payment_status Pending|Successful|Rejected, sub_total, grand_total, order_date, order_status Pending|Processing|On the way|Completed|Cancelled, cancel_reason, note NOT NULL)`; `order_items(id, order_id, itemName, image, quantity, price, total_price)`
- `reservations(reservation_id, email, name, contact, noOfGuests, reservedTime, reservedDate, status Pending|On Process|Completed|Cancelled)`; `reviews(review_id, email, order_id, rating, review_text, review_date, status approved|pending|rejected, response)`

**Login.** Customers: `$_SESSION['userloggedin']` and `$_SESSION['email']`. Admins: `$_SESSION['adminloggedin']`. One form for both: `dblogin.php` checks `users`, then `staff` with role admin or superadmin. Sample admin: `admin@gmail.com` / `admin2024`.

**Recipes**
- *Dish field:* column in `restaurant.sql`; add and edit modals in `Admin/admin_menu.php`; the SQL in `Admin/add_item.php` and `Admin/edit_item.php`; output in `menu.php` (and `index.php` for popular dishes). If it matters after ordering, also `cart`, `action.php`, `order_items` and the item loop in `process_order.php`.
- *Order field:* column in `orders`; input in `order_review.php`; `INSERT` in `process_order.php`; output in `order_confirm.php`, `fetch_orders.php` with `orders.php`, and `Admin/view_order.php`.
- *Price rule* (discount, coupon, tax, minimum): totals are worked out in JS in `cart.php`, again in `order_review.php`, and `process_order.php` trusts the hidden form fields. Compute the final amount in `process_order.php` from the cart rows and show the same in the other two. The delivery fee, 130 and 0 for Takeaway, is fixed in `cart.php`, `order_review.php` and `Admin/view_order.php`.
- *Order status:* the enum in `restaurant.sql`, the select in `Admin/view_order.php`, the filter in `Admin/admin_orders.php`, the tabs in `orders.php`.
- *Reservation field or rule:* form in `index.php`, check and `INSERT` in `reservations.php`, admin table and modals in `Admin/reservations.php` with `Admin/add_reservation.php` and `Admin/edit_reservation.php`. There is no check for free tables or past dates.
- *New customer page:* `session_start()`, `include 'db_connection.php'`, then `nav-logged.php` or `navbar.php` depending on `$_SESSION['userloggedin']`, and `footer.html`. Add the link in both headers.
- *New admin page:* copy the top of `Admin/users.php`: session check, `include 'db_connection.php'`, `include 'sidebar.php'`. `sidebar.php` only loads `$admin_info`; the menu list is repeated in every admin page, so add a link to each.
- *Name and look:* brand text in `navbar.php`, `nav-logged.php`, `index.php`, `footer.html` and the page titles. The category links in both headers are fixed (`menu.php#…`); `menu.php` itself reads the categories from the dishes. Currency "Rs" is written out in `cart.php`, `index.php`, `menu.php`, `order_review.php`, `order_confirm.php`, `Admin/index.php`, `Admin/admin_menu.php`, `Admin/admin_orders.php`, `Admin/view_order.php`.
- *Images:* dishes are uploaded to `uploads/`; the database keeps the file name.

**Settings.** The database login (`localhost`, `root`, no password, `restaurant`) is repeated in `db_connection.php`, `dblogin.php`, `dbregister.php`, `reservations.php` and in `Admin/` in `db_connection.php`, `index.php`, `add_reservation.php`, `add_staffs.php`, `add_user.php`, `fetch_earnings.php`, `fetch_menuitems.php`, `fetch_reservations.php`. `localhost` means the MySQL socket; use `127.0.0.1` for TCP.

**Traps**
- Customer and sample passwords are plain text and `users.password` holds only 20 characters. For `password_hash`, widen it to 255 and change `dbregister.php`, `dblogin.php`, `profile.php` and `Admin/add_user.php`.
- Most admin action files (`add_*`, `edit_*`, `delete_*`, `fetch_*`, `update_popular_status.php`, `update_status.php`) do not check the login. `cancel_order.php` does not check who owns the order.
- Many pages print database text without `htmlspecialchars`.
- `menu.php` fills `.pid` from `$row['id']`, which does not exist (the column is `itemId`), and prints a warning.
- `Admin/view_order.php` compares with `takeaway` in lowercase, so Takeaway orders show the delivery fee. The filter in `Admin/admin_orders.php` offers "On Process", which orders never have.
- `submit_reviews.php` uses the undefined `$reviewResponse`; a second review for the same order adds a second row.
- Card payment is only a label, nothing is charged.
