## Запуск через Docker Compose

Потрібні Git, Docker і Docker Compose.

1. Клонувати репозиторій:

   ```bash
   git clone https://github.com/bedrovkyrylo/TRSK-LAB4
   cd TRSK-LAB4
   ```

2. Запустити (міграції бази застосовуються автоматично):

   ```bash
   docker compose up --build
   ```

3. Створити адміністратора (в іншому терміналі). Звичайна реєстрація завжди дає роль `user`, тому перший адміністратор створюється командою на сервері:

   ```bash
   docker compose exec app flask --app app.views create-admin --name admin --password AdminPass123
   ```

4. Зареєструвати користувача і увійти:

   ```bash
   curl -X POST http://localhost:8080/register -H "Content-Type: application/json" -d '{"name": "ivan", "password": "StrongPass123"}'
   curl -X POST http://localhost:8080/login -H "Content-Type: application/json" -d '{"name": "ivan", "password": "StrongPass123"}'
   ```

   Відповідь на вхід містить `access_token`. Його передають у заголовку `Authorization: Bearer <access_token>`.

5. Зупинити:

   ```bash
   docker compose down
   ```

## Аутентифікація

- Паролі зберігаються як хеш Argon2id, у відкритому вигляді пароль ніде не зберігається.
- `POST /login` видає Access JWT з ролями в claims, токен діє 1 годину.
- Відсутній, некоректний або прострочений токен дає `401 Unauthorized`.

## Ролі

| Роль | Можливості |
|---|---|
| `user` | Працює лише зі своїми даними: власні категорії та записи. Адміністративні ендпоінти дають `403`, чужі дані дають `404`. |
| `auditor` | Лише читання: користувачі, категорії, записи будь-якого користувача. Спроба запису дає `403`. |
| `admin` | Повний доступ: глобальні категорії, видалення користувачів і записів, зміна ролей. |

## Ендпоінти

| Метод | Адреса | Доступ |
|---|---|---|
| GET | `/healthz/live`, `/healthz/ready` | публічно |
| POST | `/register`, `/login` | публічно |
| GET | `/users` | auditor, admin |
| GET | `/user/<user_id>` | user (лише свій), auditor, admin |
| DELETE | `/user/<user_id>` | admin |
| PATCH | `/user/<user_id>/role` | admin |
| GET | `/category` | усі ролі (user бачить глобальні та свої) |
| POST | `/category` | user (своя категорія), admin |
| POST | `/category/global` | admin |
| DELETE | `/category/<category_id>` | user (лише своя), admin |
| POST | `/record` | user (свої витрати), admin |
| GET | `/record/<record_id>` | user (лише свої), auditor, admin |
| DELETE | `/record/<record_id>` | user (лише свої), admin |
| GET | `/record?user_id=X&category_id=Y` | user (лише свої), auditor, admin |

`GET /record` без query-параметрів повертає `400 Bad Request`.

## Автотести

Тести потребують запущеного PostgreSQL. Тестова база `expense_test` створюється автоматично.

```bash
docker compose up -d db
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pytest -v
```

У GitHub Actions тести запускаються автоматично з сервісним контейнером PostgreSQL.

## Bruno

Колекція запитів лежить у `bruno_collection/`: відкрити в Bruno через **Open Collection**, вибрати середовище `local` (змінна `baseUrl`). Токен зберігається автоматично після запитів `Login as ...`, тож для зміни ролі достатньо виконати відповідний вхід.
