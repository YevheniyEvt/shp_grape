# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Rules
- Answer in Ukrainian.
- All documentation in code like docstrings and comments written in English.
- Planning context lives in @.context (gitignored, like `.claude/`). When the user says "починаємо етап N" or "завершуємо етап N", use the `stage` skill.

## Environment

- Windows 11 + PyCharm. Django sits at the repo root and the config package `shp_grape/` must keep its name, because PyCharm's Django facet points to `shp_grape/settings.py` and `manage.py`.
- Python 3.14 with packages managed by **uv** (`pyproject.toml`, `uv.lock`, `.venv` at the root). Run Python tools with `uv run …`.
- Node 24 for the Next.js frontend in `frontend/`.
- PostgreSQL 17 runs in Docker (`docker-compose.yml`, service `db`). Docker Desktop must be running.
- `just` and GNU gettext are installed with winget, at `%LOCALAPPDATA%\Programs\gettext-iconv\bin`. When Git Bash cannot find them, add that folder and `%LOCALAPPDATA%\Microsoft\WinGet\Links` to `PATH`.
- Configuration comes from `.env`; copy `.env.example`. The frontend reads `frontend/.env.local`; copy `frontend/.env.local.example`.

## Commands

Prefer the `justfile` recipes; `just` lists them all. Add any new recurring command there.

```
just setup                 # uv sync, npm ci, git hooks, start db, migrate, compilemessages
just up / down             # PostgreSQL in Docker
just run                   # Django at http://127.0.0.1:8000 (/api/docs/ = Swagger, /admin/)
just front                 # Next.js at http://localhost:3000 (needs the Django API running)
just worker                # background task worker (only with TASKS_BACKEND=django_tasks_db.DatabaseBackend)
just migrate / makemigrations [app]   # migrate also runs createcachetable
just test [pytest args]    # e.g. just test apps/core/tests/test_api.py -k health
just test-front            # Vitest
just lint / fmt            # ruff + eslint + tsc + prettier
just e2e [args]            # Playwright: production build on :3100 + API (order, redirects, 404)
just translations          # missing uk strings in .po (--check fails CI) + DB objects without en
just images                # generate missing imagekit renditions (after adding an ImageSpecField)
just messages              # extract strings into locale/*/LC_MESSAGES/{django,djangojs}.po
just compilemessages       # .po -> .mo (.mo files are not committed)
just gen-api               # regenerate frontend/src/types/api.ts from the running API
just check                 # everything CI runs
just bump                  # release: version + CHANGELOG + tag (commitizen)
```

To run a single test without `just`, use `uv run pytest path/to/test_file.py::test_name`. pytest runs with `-n auto --reuse-db`; add `--create-db` after changing migrations. To run one frontend test file: `cd frontend; npx vitest run src/i18n/gettext.test.ts`.

## Architecture

### Backend (Django REST API)
- `shp_grape/settings.py` reads `.env` via django-environ. `settings_test.py` (used by pytest) switches to an MD5 hasher, in-memory file storage, the locmem cache and immediate tasks; Django's test setup replaces `MAILERS` with locmem (tests of the site mail backend enable it with `override_settings`). The cache is `DatabaseCache` (no Redis in the MVP). Email uses the Django 6.1 `MAILERS` setting.
- Apps live in `apps/` (`core`, `catalog`, `content`, `orders`, `inventory`, `notifications`).
- Each app keeps views and serializers thin, with logic in `services.py` / `selectors.py`. Tests live in `apps/<app>/tests/`, and the shared fixtures (`api_client`, `user`, `language`) are in the root `conftest.py`.
- `apps/core` holds `TimeStampedModel`, `SlugNaturalKeyManager`, `slugs.py` (`AutoSlugMixin`), `richtext.py` (`RichTextField`, django-prose-editor with nh3 sanitizing), the migration that enables the `pg_trgm` and `unaccent` extensions, and these endpoints:
  - `/api/health/` returns the status, the database check and the version;
  - `/api/i18n/languages/` lists the site languages;
  - `/api/i18n/<lang>/` serves the `djangojs` catalog (JSONCatalog).
- The project version comes from `[project].version` in `pyproject.toml` (`apps/core/version.py`).
- `ADMIN_URL` is configurable through the environment. `AdminLanguageMiddleware` always shows the admin in `ADMIN_LANGUAGE_CODE` (uk); the API follows `Accept-Language`. Shared admin CSS is `apps/core/static/core/admin.css`. The version is shown next to the site name and on the login page.
- **Admin (stage 9, django-unfold):** building blocks are in `apps/core/admin.py`: `BaseAdmin` / `TranslatedAdmin`, `SortableAdminMixin` and `SortableTranslatedInline` (drag order through unfold `ordering_field`), `LimitedFieldsMixin` (without `details_permission` only `basic_fields` are editable: form, list, adding), `HistoryAdmin` (django-simple-history, read-only), `SingletonAdmin` (django-solo with the unfold templates: solo's own ones break the object tools). Menu: `apps/core/admin_site.py`; home page: `apps/core/dashboard.py` + `templates/admin/index.html`. Never put a dotted permission name into unfold `@action(permissions=...)`: its check queries the database and breaks `migrate` on an empty one; write a `has_<name>_permission` method. Coloured badges: `@display(label={key: "success"|"warning"|"danger"|"info"})` and return `(key, text)`; with `label=True` a tuple renders as grey badges. unfold has no Ukrainian catalog: its visible strings are listed in `apps/core/theme_strings.py`.
- **Import/export:** `apps/core/imports.py` (`TableResource` on django-import-export; rules in the module docstring: rows by `slug`, empty cell = unchanged, `-` = clear, any error cancels the file; bulk writes with history). Tables are in `<app>/resources.py`; photos from a ZIP in `apps/catalog/photo_import.py`. Escape exported cells with `escape_formula` (customers' texts are untrusted).
- **History:** `Order` uses `HistoricalRecords` without personal data; `Variety` is registered in `translation.py` (language columns exist only there). Bulk changes must use `bulk_*_with_history`.
- **Documents:** PDF with fpdf2 (`apps/core/pdf.py`, DejaVu fonts in `apps/core/fonts/`): `apps/orders/documents.py` (invoices, picking list), `apps/catalog/pricelist.py` (PDF/XLSX).
- **Roles:** groups "Власник" and "Менеджер" from the migrations `core/0002_default_roles` and `core/0003_inventory_roles`; a new model needs a migration that adds its permissions. Tests: `apps/core/tests/test_roles.py`.
- **Revalidation:** `apps/core/revalidation.py` posts cache tags (`catalog`, `content`) to Next.js after the commit (`REVALIDATE_URL`, `REVALIDATE_SECRET`; off while empty). `QuerySet.update()` and bulk writes send no signals: call `revalidation.revalidate(tag)`.
- `apps/catalog`: `Variety` (+ `VarietyPhoto` with imagekit WebP renditions `thumb`/`medium`/`large`, generated on save, and `VarietyVideo`) and the reference lists `RipeningPeriod`, `BerryColor`, `PulpConsistency`, `Taste`, `GrowthVigor`. Translated fields are registered in `translation.py`; `first_letter_<lang>` is computed in `save()`. Search, range overlap, similar varieties and letters live in `selectors.py`; the view counter and bulk photo upload live in `services.py`; filters are in `filters.py`. Factories are in `apps/catalog/tests/factories.py`. Endpoints under `/api/catalog/`:
  - `varieties/` (filters, `search`, `ordering`, `page`/`page_size`) and `varieties/<slug>/`;
  - `POST varieties/<slug>/view/`, `filters/`, `letters/`, `photos/random/?limit=`;
  - `sales-windows/` (open and upcoming, with `is_open`) and `POST notify/` (back-in-stock request, throttled, honeypot).
  - Varieties carry no prices: the list and detail return `products` (`Offer`: `kind`, `unit`, `price`, `orderable`, `available`, `stock_left`, `reason`); filters `in_stock` and `kind`.
- `apps/inventory` (stage 10): `Product` (variety × kind: cutting/sapling by the piece, grapes by the whole kg; `price`, `is_active`, `on_hand`, `reserved`, `low_stock_threshold`), `StockMovement` (the journal, the source of truth: counters always equal the sums of its deltas), `SalesWindow` (a kind with windows is sold only inside them; translated `banner`), `StockNotification`.
  - Every stock change goes through `services.py` (`receive`, `write_off`, `count`, `apply`, `sync_order`): it locks products in pk order (`select_for_update`), checks `0 <= reserved <= on_hand` (also a DB constraint), writes a movement and revalidates `catalog`. Never update the counters directly.
  - Orders: new/confirmed reserve, shipped/done ship, cancelled releases; `orders.services.sync_order_stock` derives the change from the journal, so any status jump is safe. `place_order` locks products and reserves; `check_items` adds `out_of_season` / `insufficient_stock`.
  - Back-in-stock emails (`emails.py`) go out `on_commit` when free stock goes from 0 to more (while turned off in the mail settings, the requests wait).
  - Admin: products (inline in the variety too), «Змінити залишок» form, XLSX/CSV stock table (`stock_import.py`: export, fill `receive`/`count`, import; any error cancels the file), read-only journal, low-stock dashboard block and menu badges.
- Use `selectors.localized("name")` to sort or annotate by a translated field: modeltranslation stores missing translations as NULL, and it rewrites `Meta.ordering` into an explicit `order_by`.
- `apps/content`: `SiteSettings` (django-solo singleton: name, tagline, welcome text, hero photo, contacts with phones one per line, map point, price list, social links, page background), `News` and `Article` (shared abstract `Publication`; a future `published_at` hides an entry), `ArticlePhoto`/`ArticleVideo`, `UsefulLink`, `Page` (the About page has the slug `about`, created by a data migration), `GalleryAlbum`/`GalleryPhoto` (the cover is the first photo). Photos get imagekit WebP renditions `thumb`/`medium`/`large`. Selectors include the home aggregate and the photo feed (a UNION of album and variety photos, paginated in the database). Endpoints under `/api/content/`: `settings/`, `home/`, `news/`, `articles/` (+ `<slug>/`), `links/`, `pages/<slug>/`, `gallery/albums/` (+ `<slug>/`), `gallery/photos/?page=`.
- `apps/orders`: `Order` + `OrderItem` (variety name and unit price are a snapshot; the FK becomes NULL if the variety is deleted), `PreOrder`, `ContactMessage`. Each stores the request `language`. `selectors.check_items` compares cart items with the products (`not_found` / `unavailable` / `out_of_season` / `insufficient_stock` / `price_changed`); `services.place_order` locks the products (`select_for_update`), reserves the stock, rejects any problem with `OrderRejected`, generates the number `YYMMDD-NNNN` and sends emails in `transaction.on_commit`. `emails.py` renders `orders/email/*.txt|html` through `apps.notifications`: staff recipients always get Ukrainian, the customer gets the order language; a status change to confirmed/shipped/cancelled (`services.status_changed`, from the admin action and the order form) emails the customer. Phones are normalised to `+<digits>` by `phones.normalize_phone`. Endpoints under `/api/`: `cart/validate/`, `orders/` (409 with the checked items when something changed), `preorders/`, `contact/`. They are anonymous, throttled per IP (`ScopedRateThrottle`, rates in `REST_FRAMEWORK.DEFAULT_THROTTLE_RATES`) and have a honeypot field `website`. The admin cannot add requests (they come from the site); status actions and phone search by digits. Settings: `DEFAULT_FROM_EMAIL`, `BACKEND_URL` (admin links in emails).
- `apps/notifications` (stage 11, email out of the box): `MailSettings` (django-solo: SMTP server, port, TLS/SSL, login, password encrypted with django-fernet-encrypted-fields from `SECRET_KEY` + `SALT_KEY`, sender, switches for customer emails; Gmail defaults by data migration), `NotificationRecipient` (staff addresses with subscriptions: orders, pre-orders, messages), `EmailFailure` (event, attempts, error type and SMTP code; no addresses or texts).
  - `backend.SiteEmailBackend` is `MAILERS["default"]`: on each send it uses the mailbox from the admin, or the fallback `EMAIL_BACKEND` from `.env` (console in dev) until the login and password are set. No restart after a change.
  - `services.notify_staff` / `notify_customer` render the email at once and queue `tasks.deliver` (django.tasks): retries 1 and 5 minutes later when the backend can defer; a wrong password or a refused address is not retried; the last failure goes to `EmailFailure` and the log (Telegram alert). `TASKS_BACKEND`: immediate in dev/tests, `django_tasks_db.DatabaseBackend` + `just worker` in production.
  - Admin (owner only): mail settings with Gmail app-password help and «Надіслати тестовий лист» (`services.send_test_email`, plain-language errors from `errors.py`), recipients, failed emails. The password field has browser autofill turned off and shows only a placeholder; a Gmail password must have 16 letters.
  - Addresses in reserved test domains (`models.is_deliverable`: `example.com`, `.test`, …) never become recipients: the migration and `seed_demo` skip them.

### Frontend (`frontend/`, Next.js 16 App Router)
- **Next.js 16 differs from older versions.** Read `frontend/node_modules/next/dist/docs/` before using an unfamiliar API (see `frontend/AGENTS.md`):
  - `proxy.ts` replaces `middleware.ts`;
  - `cacheComponents` is on: cache data with `"use cache"` + `cacheLife`;
  - `next/root-params` provides the `lang` root param;
  - pages that should not be validated for instant navigation export `instant = false`.
  - the dev server trusts only `localhost`: any other host (e.g. `127.0.0.1`) must be in `allowedDevOrigins` in `next.config.ts`, otherwise HMR and dev chunks are blocked and the page never hydrates (no button works).
- **Routing:** every route lives under `src/app/[lang]/`. `src/proxy.ts`, with its logic in `src/i18n/routing.ts`:
  - serves `uk` without a prefix by rewriting `/x` to `/uk/x`;
  - redirects `/uk/x` to `/x`;
  - serves `/en/x` as is;
  - honours the `NEXT_LOCALE` cookie.
- **Unknown URLs** hit `[lang]/[...rest]` and render the localized `not-found.tsx`.
- **i18n:**
  - UI strings use `t()` / `nt()` / `pt()` with English msgids. Never hardcode UI text.
  - Server Components call `getTranslator()` from `src/i18n/server.ts`; Client Components call `useT()` from `src/i18n/client.tsx`.
  - Translations come from Django's `djangojs.po`, through `/api/i18n/<lang>/`.
  - `uv run manage.py makemessages_frontend` (in `apps/core/i18n.py`) extracts the strings from TSX. Only literal string arguments are extractable.
  - Menu labels are built in `src/config/site.ts` via `getMainNav({ t })`.
- **UI:**
  - shadcn/ui (Radix, nova preset) components are in `src/components/ui/`, and layout pieces (header, footer, mobile menu, language switcher) in `src/components/layout/`.
  - Theme tokens (grape purple primary, leaf-green accent, warm background; Manrope/Lora fonts) are in `src/app/globals.css`.
- **API client:** `src/lib/api/client.ts` (`apiFetch`, re-exported from `@/lib/api`) sends `Accept-Language`. Generated API types are in `src/types/api.ts`.
  - `src/lib/api/catalog.ts`: cached server-only reads (`"use cache"` + `cacheLife`). Never import it into a Client Component; browser calls live in `src/lib/api/views.ts`.
- **Catalog (stage 4):**
  - The URL is the state: `src/lib/catalog-query.ts` parses `searchParams` and builds canonical query strings (same names as the API filters). Client controls change the URL through `useCatalogNavigation`.
  - Pages read `searchParams`/`params` inside `<Suspense>` so the title stays in the static shell (Cache Components). Exception: the variety page is prerendered for every slug (`generateStaticParams` with `staticParams()` from `src/lib/known-slugs.ts`) and has no `<Suspense>`, so its LCP photo is in the static HTML.
  - Components: `src/components/catalog/` (card, filters, search, sort, alphabet, pagination) and `src/components/variety/` (gallery with yet-another-react-lightbox, price block, characteristics, videos with react-lite-youtube-embed, view counter, print).
  - Images use `next/image` with `unoptimized`: the backend already serves imagekit WebP renditions, and `width/height` from the API prevent layout shift.
  - Server-rendered presentational components take `t`/`locale` as props, so Vitest can render them without a server.
  - Cached reads are tagged (`src/lib/cache-tags.ts`): call `cacheTag` in every new `"use cache"` read of the API. `POST /api/revalidate` expires the tags. `staticParams()` puts a placeholder slug first on purpose (its cached data stays in the fallback shell, out of reach of `revalidateTag`).
- **Content (stage 5):** `src/lib/api/content.ts` (settings, home, news, articles, links, pages, gallery). Pages: home, `/news`, `/articles` (+ `[slug]`), `/links`, `/about`, `/gallery`, `/gallery/[slug]`, `/gallery/all` (infinite scroll), `/contacts`. Shared pieces: `components/common/` (`Pagination`, `RichText` with @tailwindcss/typography), `components/media/` (`PhotoAlbum`/`InfinitePhotoAlbum` with react-photo-album + lightbox, `YouTubeVideos`), `components/content/`. Header and footer read contacts from `getSiteSettings(locale)`; `src/config/site.ts` holds pure helpers (`siteName`, `socialLinks`, `mapEmbedUrl`).
- **Cart and forms (stage 6):**
  - Cart: Zustand store `src/lib/cart/store.ts` with `persist` (localStorage, `skipHydration`); pure logic in `src/lib/cart/cart.ts`. `<CartHydration />` in the root layout loads the saved cart after the first render and syncs tabs; cart-dependent UI waits for `useCartHydrated()` (no hydration mismatch).
  - Components in `src/components/cart/` (add-to-cart button with a sonner toast, header count, cart view, checkout form). Pages: `/cart`, `/checkout`, `/order/success/[number]`, `/preorder`; the contacts form sends to `/api/contact/`.
  - Forms: react-hook-form + zod schemas built from the translator (`src/lib/form-schemas.ts`), shared pieces in `src/components/forms/` (`FormField`, `Honeypot`, `PhoneInput` with the `+380` mask from `src/lib/forms.ts`). Browser calls live in `src/lib/api/orders.ts` and return errors as values.
  - The cart is checked with `cart/validate` when the cart or checkout opens; the order sends the prices the customer saw, so any change comes back as 409 and updates the cart.
- **SEO and polish (stage 7):**
  - `src/config/seo.ts` (`siteUrl`, `pageAlternates` with canonical + hreflang, `indexingEnabled`: the site is `noindex` and closed in `robots.txt` until `NEXT_PUBLIC_SITE_INDEXING=true`), `src/config/structured-data.ts` (JSON-LD via `components/common/json-ld`), `app/sitemap.ts`, `app/robots.ts`, icons, OG image, `manifest`.
  - Old site URLs: 301 from `src/config/legacy-redirects.ts` (`next.config.ts` `redirects()`).
  - Real HTTP 404 for unknown detail slugs: `proxy.ts` checks them against `/api/content/sitemap/` (`src/lib/known-slugs.ts`, 1-minute memory cache) and rewrites to the catch-all not-found page.
  - Performance: `npm run lighthouse` (`scripts/lighthouse.mjs`, median of `LIGHTHOUSE_RUNS` mobile runs against `next start -p 3100`, build with `NEXT_PUBLIC_SITE_INDEXING=true`). Keep the LCP photo light: `fetchPriority="high"`, the home hero uses `<picture>` with `hero_image_mobile`; `next/image` `preload` and `react-dom` `preconnect()` from Server Components do not reach `<head>`. Heavy client widgets (Sentry, lightbox, mobile menu, language switcher) load lazily.
- **Inventory (stage 10):** `src/lib/products.ts` (kinds, units, labels, card offer and "from" price; piece and kg prices are never compared). The price block on the variety page caps the quantity at `available`, shows "N left" and a back-in-stock form (`components/variety/notify-form.tsx`). `components/catalog/season-banner.tsx` (home and catalog, from `getSalesWindows`). Grapes for sale are found with the catalog `kind` filter (`?kind=grapes`); there is no separate menu item. The cart lowers a quantity to `stock` on `insufficient_stock`; `out_of_season` blocks checkout like `unavailable`.
- **Tests:** `vitest.setup.ts` adds jest-dom, `cleanup` after each test and a `ResizeObserver` stub for Radix. Shared catalog fixtures (`makeVariety`, `makeOffer`, …) are in `src/components/catalog/test-utils.ts`.

### Conventions
- Translations:
  - DB content is translated with django-modeltranslation.
  - Static text uses gettext only. The `.po` files are the single source; there are no JSON message files.
  - Slugs are transliterated automatically from the Ukrainian name (KMU 2010), are unique, and never change when the object is renamed. Inherit `AutoSlugMixin` from `apps/core/slugs.py`.
- Reference data (lists like ripening periods, berry colours, tastes; a default `SiteSettings` row) is created by data migrations with uk + en values, wherever a model has sensible defaults. Freeze the values and slugs in the migration, use `get_or_create` by slug so admin edits survive, and make the reverse delete only unused rows. Example: `apps/catalog/migrations/0003_default_dictionaries.py`.
- Development and demo data come from `seed_demo` (`just seed`, `just seed-reset`; command in `apps/core/management/commands/`). Catalog demo data is frozen in `apps/catalog/demo.py` (invented varieties, no factory-boy: it is a dev-only dependency). The command is idempotent by slug and never touches existing or non-demo objects; `--reset` recreates only the demo objects. Own photos go to `fixtures/demo/photos/<slug>/` (record sources in `fixtures/demo/CREDITS.md`), otherwise Pillow draws placeholders. It also creates a superuser from `DJANGO_SUPERUSER_*` and a manager from `DEMO_MANAGER_*`. Never scrape the source site.
- Tests:
  - All business logic must be covered by tests, as described in `.context/03-testing.md`.
  - Never write transactional tests (`django_db(transaction=True)`): their flush deletes the rows of data migrations for the next tests on the reused database. Run code that commits inside the usual test transaction.
  - Coverage must be at least 85% overall (enforced by pytest-cov) and at least 95% for services, selectors and utilities.
- Git:
  - Commits use Conventional Commits in English, checked by a commitizen commit-msg hook. Pre-commit also runs ruff, prettier and eslint.
  - Each stage gets a branch `stage/NN-<name>` with a PR to `main`. CI is `.github/workflows/ci.yml`.
  - There is one SemVer version, in `pyproject.toml` and mirrored in `frontend/package.json`.
- Monitoring (see `.context/04-monitoring.md`; deploy wiring in stage 8):
  - Sentry for the backend and frontend (disabled without a DSN, no personal data collected);
  - `LOGGING`: readable text in development, JSON in production;
  - error alerts go to the admin's Telegram through `apps/core/monitoring.py` (`send_ops_alert`, `TelegramAlertHandler`; deduplicated and rate-limited, disabled when no token is set); frontend errors arrive via `POST /api/ops/sentry-webhook/` (secret header);
  - never log customer personal data.
- Prefer existing Django and React libraries over custom code.
