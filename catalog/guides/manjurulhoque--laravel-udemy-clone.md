commit: 41d92593b1f204a36aa947a723f7a7d8867908a4

**How it works.** Laravel 10, PHP 8.2, Blade with Bootstrap 4 and jQuery. Models are directly in `app/` (namespace `App`, not `App\Models`). `routes/web.php` uses string controllers (`'CourseController@show'`). CSS and JS in `public/frontend` are ready to use: edit `public/frontend/css/main.css`, no npm build is needed. The cart is `darryldecode/cart`, kept in the session.

**Routes** (`routes/web.php`)
- Public: `/`, `category/{slug}/courses`, `courses/{id}`, `my-carts`, `cart/add`, `cart/remove/{id}`, `GET enroll`
- Logged in: `my-courses`, `my-courses/{course}/lesson/{id}`, `profile` (also credentials, photo), `POST review`, `instructor/become`
- Instructor (middleware `instructor`): `instructor/courses` list, create, edit, delete, and lessons add and remove
- Login and registration: laravel/ui routes, but the forms are modals in `resources/views/partials/footer.blade.php` (`#signInModal`, `#signUpModal`). `routes/api.php` has a small JWT login.

**Data** (`database/migrations`)
- `users(first_name, last_name, email, password, photo, is_instructor)`
- `categories(title, slug)`
- `courses(title, short_description, description, outcomes, section, requirements, language, price, level, thumbnail, video_url, visibility, category_id, user_id)`; the first six are NOT NULL
- `lessons(course_id, title, duration, video)`, `enrolls(user_id, course_id)`, `reviews(user_id, course_id, rating, review NOT NULL)`
- Missing: search, quizzes, progress, certificates, coupons, payment, wishlist, admin role. The search box, the wishlist hearts and "Forgot password" are only drawn.

**Recipes**
- *Course field:* a new migration; rules in both `app/Http/Requests/StoreCourseRequest.php` and `app/Http/Requests/UpdateCourseRequest.php`; input in `resources/views/instructor/courses/_form.blade.php` (shared by create and edit); output in `resources/views/course_details.blade.php`, and on the cards in `resources/views/home.blade.php` and `resources/views/courses_by_category.blade.php`.
- *Lesson field:* a migration, rules in `app/Http/Requests/StoreLessonRequest.php` (saved by `app/Http/Controllers/InstructorCourseController.php:storeLesson`), the form in `resources/views/instructor/courses/edit.blade.php`, output in `resources/views/users/lesson.blade.php`.
- *Search or filter:* the home form already sends `GET /?q=`, but `app/Http/Controllers/HomeController.php` ignores it; the form in `resources/views/partials/navbar.blade.php` has an empty action. Add a route and a controller method, point both forms to it, and reuse the list markup of `courses_by_category.blade.php` with `paginate()`.
- *Progress, quiz, certificate:* a table with `user_id` and `lesson_id` or `course_id`, a model, a POST route in the `auth` group, a button in `resources/views/users/lesson.blade.php` (it gets `$course`, `$lessons`, `$video`), and the status on the my-courses page. In that view the loop variable `$lesson` overwrites any `$lesson` passed in, so use another name for the current one.
- *Payment or free enrollment:* the checkout is `handleCheckOut` in `resources/views/carts.blade.php`, then `#paymentModal` in `footer.blade.php`, then `GET /enroll`, which enrolls everything in the cart without payment. Put new rules there, make it POST with `auth`, and use `Enroll::firstOrCreate`, because it creates duplicates now.
- *Admin area:* a boolean in `users`, a middleware like `app/Http/Middleware/EnsureUserIsInstructor.php` with its alias in `app/Http/Kernel.php`, a route group, views that extend `layouts.app`.
- *New page:* `@extends('layouts.app')` and `@section('content')`; page JS in `@section('scripts')`, page CSS in `@push('styles')`; links in `resources/views/partials/navbar.blade.php`.
- *Name and look:* "Udemy Clone" in `resources/views/partials/navbar.blade.php`, `<title>` in `resources/views/layouts/app.blade.php`, the hero in `home.blade.php`, footer in `resources/views/partials/footer.blade.php`, colors in `public/frontend/css/main.css`. Prices print `$` in each view.
- *Sample content:* `database/data/learning_catalog.php`, read by the seeders (20 categories with 5 courses each, 5 lessons per course). Login after seeding: `test@example.com` / `password`, an instructor.

**Settings.** `.env`: `DB_*` (the example names the database `homestead`), `APP_KEY` (`php artisan key:generate`), `JWT_SECRET` for the API only. SQLite works for tests, but its lines in `phpunit.xml` are commented out, so tests otherwise use the database from `.env`. Course and profile photos need no storage link; profile photos go to `public/images`.

**Traps**
- `app/Lesson.php` has no `$guarded` or `$fillable`, so an instructor's "Add lesson" fails with a mass-assignment error. Add `protected $guarded = [];`. The seeders are not affected.
- Leaving "section" or "requirements" empty in the course form gives a database error: Laravel turns empty text into null, but the columns are NOT NULL. Make them nullable in a migration or save `''`.
- `app/Http/Controllers/UserController.php:lesson` checks enrollment without `->exists()`, so the check never blocks: everybody who is logged in can watch every lesson. Fix it when access matters.
- Videos: only YouTube addresses with `v=` work, because the id is cut out after it and shown in a YouTube iframe.
- `app/Course.php:getAverageAttribute` averages only the ratings of the current user. For a real average use `$course->reviews()->avg('rating')`; the home page uses `reviews_avg_rating`.
- `course_details.blade.php` has fixed numbers (5 stars, "20 ratings", "100 students enrolled", "2 hours", the instructor's figures), and `courses_by_category.blade.php` too (stars, "3 hours", "English"). It prints `$review->user->name`, which does not exist: use `first_name` and `last_name`.
- `home.blade.php` prints `$course->category?->name`; the column is `title`, so the fallback text shows. Its "Already purchased" check ignores the user.
- The cart heading shows the total price where the number of courses should be.
