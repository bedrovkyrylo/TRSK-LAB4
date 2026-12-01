import os
from datetime import datetime, timedelta, timezone

import click
from flask import Flask, jsonify, request
from flask_jwt_extended import JWTManager, create_access_token
from flask_migrate import Migrate
from marshmallow import ValidationError
from sqlalchemy import or_, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.auth import (
    ROLE_ADMIN,
    ROLE_AUDITOR,
    ROLE_USER,
    ROLES,
    current_role,
    current_user_id,
    forbidden_response,
    hash_password,
    roles_required,
    verify_password,
)
from app.models import CategoryModel, RecordModel, UserModel, db
from app.schemas import (
    CategoryInSchema,
    CategoryOutSchema,
    CategoryQuerySchema,
    GlobalCategoryInSchema,
    LoginSchema,
    RecordInSchema,
    RecordOutSchema,
    RecordQuerySchema,
    RegisterSchema,
    RoleUpdateSchema,
    UserOutSchema,
)

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ["DATABASE_URL"]
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["JWT_SECRET_KEY"] = os.environ["JWT_SECRET_KEY"]
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=1)

db.init_app(app)
migrate = Migrate(app, db)
jwt = JWTManager(app)

register_in = RegisterSchema()
login_in = LoginSchema()
role_in = RoleUpdateSchema()
category_in = CategoryInSchema()
global_category_in = GlobalCategoryInSchema()
category_query = CategoryQuerySchema()
record_in = RecordInSchema()
record_query = RecordQuerySchema()
user_out = UserOutSchema()
category_out = CategoryOutSchema()
record_out = RecordOutSchema()


def utc_now_iso():
    return datetime.now(timezone.utc).isoformat()


def error_response(error, message, status):
    return jsonify({"error": error, "message": message}), status


def validation_error(messages):
    return jsonify({
        "error": "invalid_request",
        "message": "Validation failed",
        "errors": messages,
    }), 400


@jwt.unauthorized_loader
def missing_token(reason):
    return error_response("unauthorized", "Authorization token is missing", 401)


@jwt.invalid_token_loader
def invalid_token(reason):
    return error_response("unauthorized", "Authorization token is invalid", 401)


@jwt.expired_token_loader
def expired_token(jwt_header, jwt_payload):
    return error_response("unauthorized", "Authorization token has expired", 401)


@app.route("/healthz/live", methods=["GET"])
def liveness_check():
    return jsonify({
        "status": "alive",
        "timestamp": utc_now_iso(),
    }), 200


@app.route("/healthz/ready", methods=["GET"])
def readiness_check():
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({
            "status": "not_ready",
            "database": "unavailable",
            "timestamp": utc_now_iso(),
        }), 503
    return jsonify({
        "status": "ready",
        "database": "connected",
        "timestamp": utc_now_iso(),
    }), 200


@app.route("/register", methods=["POST"])
def register():
    try:
        data = register_in.load(request.get_json(silent=True))
    except ValidationError as err:
        return validation_error(err.messages)

    user = UserModel(
        name=data["name"],
        password_hash=hash_password(data["password"]),
        role=ROLE_USER,
    )
    db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return error_response(
            "conflict", f"User '{data['name']}' already exists", 409
        )
    return jsonify(user_out.dump(user)), 201


@app.route("/login", methods=["POST"])
def login():
    try:
        data = login_in.load(request.get_json(silent=True))
    except ValidationError as err:
        return validation_error(err.messages)

    user = UserModel.query.filter_by(name=data["name"]).first()
    if user is None or not verify_password(data["password"], user.password_hash):
        return error_response("unauthorized", "Invalid name or password", 401)

    token = create_access_token(
        identity=str(user.id), additional_claims={"roles": [user.role]}
    )
    return jsonify({"access_token": token, "token_type": "Bearer"}), 200


@app.route("/users", methods=["GET"])
@roles_required(ROLE_AUDITOR, ROLE_ADMIN)
def get_users():
    items = UserModel.query.order_by(UserModel.id).all()
    return jsonify(user_out.dump(items, many=True)), 200


@app.route("/user/<int:user_id>", methods=["GET"])
@roles_required(*ROLES)
def get_user(user_id):
    if current_role() == ROLE_USER and user_id != current_user_id():
        return error_response("not_found", f"User {user_id} not found", 404)
    user = db.session.get(UserModel, user_id)
    if user is None:
        return error_response("not_found", f"User {user_id} not found", 404)
    return jsonify(user_out.dump(user)), 200


@app.route("/user/<int:user_id>", methods=["DELETE"])
@roles_required(ROLE_ADMIN)
def delete_user(user_id):
    user = db.session.get(UserModel, user_id)
    if user is None:
        return error_response("not_found", f"User {user_id} not found", 404)
    db.session.delete(user)
    db.session.commit()
    return "", 204


@app.route("/user/<int:user_id>/role", methods=["PATCH"])
@roles_required(ROLE_ADMIN)
def update_user_role(user_id):
    try:
        data = role_in.load(request.get_json(silent=True))
    except ValidationError as err:
        return validation_error(err.messages)

    user = db.session.get(UserModel, user_id)
    if user is None:
        return error_response("not_found", f"User {user_id} not found", 404)
    user.role = data["role"]
    db.session.commit()
    return jsonify(user_out.dump(user)), 200


@app.route("/category", methods=["GET"])
@roles_required(*ROLES)
def get_categories():
    try:
        params = category_query.load(request.args.to_dict())
    except ValidationError as err:
        return validation_error(err.messages)

    user_id = params.get("user_id")
    if current_role() == ROLE_USER:
        if user_id is not None and user_id != current_user_id():
            return error_response("not_found", f"User {user_id} not found", 404)
        user_id = current_user_id()
    elif user_id is not None and db.session.get(UserModel, user_id) is None:
        return error_response("not_found", f"User {user_id} not found", 404)

    query = CategoryModel.query
    if user_id is not None:
        query = query.filter(
            or_(CategoryModel.user_id.is_(None), CategoryModel.user_id == user_id)
        )
    items = query.order_by(CategoryModel.id).all()
    return jsonify(category_out.dump(items, many=True)), 200


@app.route("/category", methods=["POST"])
@roles_required(ROLE_USER, ROLE_ADMIN)
def create_category():
    try:
        data = category_in.load(request.get_json(silent=True))
    except ValidationError as err:
        return validation_error(err.messages)

    owner_id = data.get("user_id", current_user_id())
    if current_role() != ROLE_ADMIN and owner_id != current_user_id():
        return error_response("not_found", f"User {owner_id} not found", 404)
    if db.session.get(UserModel, owner_id) is None:
        return error_response("not_found", f"User {owner_id} not found", 404)

    category = CategoryModel(name=data["name"], user_id=owner_id)
    db.session.add(category)
    db.session.commit()
    return jsonify(category_out.dump(category)), 201


@app.route("/category/global", methods=["POST"])
@roles_required(ROLE_ADMIN)
def create_global_category():
    try:
        data = global_category_in.load(request.get_json(silent=True))
    except ValidationError as err:
        return validation_error(err.messages)

    category = CategoryModel(name=data["name"], user_id=None)
    db.session.add(category)
    db.session.commit()
    return jsonify(category_out.dump(category)), 201


@app.route("/category/<int:category_id>", methods=["DELETE"])
@roles_required(ROLE_USER, ROLE_ADMIN)
def delete_category(category_id):
    category = db.session.get(CategoryModel, category_id)
    if category is None:
        return error_response(
            "not_found", f"Category {category_id} not found", 404
        )
    if current_role() == ROLE_USER:
        if category.user_id is None:
            return forbidden_response()
        if category.user_id != current_user_id():
            return error_response(
                "not_found", f"Category {category_id} not found", 404
            )
    db.session.delete(category)
    db.session.commit()
    return "", 204


@app.route("/record", methods=["POST"])
@roles_required(ROLE_USER, ROLE_ADMIN)
def create_record():
    try:
        data = record_in.load(request.get_json(silent=True))
    except ValidationError as err:
        return validation_error(err.messages)

    user_id = data.get("user_id", current_user_id())
    if current_role() != ROLE_ADMIN and user_id != current_user_id():
        return error_response("not_found", f"User {user_id} not found", 404)
    if db.session.get(UserModel, user_id) is None:
        return error_response("not_found", f"User {user_id} not found", 404)

    category = db.session.get(CategoryModel, data["category_id"])
    if category is None or category.user_id not in (None, user_id):
        return error_response(
            "not_found", f"Category {data['category_id']} not found", 404
        )

    record = RecordModel(
        user_id=user_id,
        category_id=data["category_id"],
        amount=data["amount"],
    )
    db.session.add(record)
    db.session.commit()
    return jsonify(record_out.dump(record)), 201


@app.route("/record/<int:record_id>", methods=["GET"])
@roles_required(*ROLES)
def get_record(record_id):
    record = db.session.get(RecordModel, record_id)
    if record is None or (
        current_role() == ROLE_USER and record.user_id != current_user_id()
    ):
        return error_response("not_found", f"Record {record_id} not found", 404)
    return jsonify(record_out.dump(record)), 200


@app.route("/record/<int:record_id>", methods=["DELETE"])
@roles_required(ROLE_USER, ROLE_ADMIN)
def delete_record(record_id):
    record = db.session.get(RecordModel, record_id)
    if record is None or (
        current_role() == ROLE_USER and record.user_id != current_user_id()
    ):
        return error_response("not_found", f"Record {record_id} not found", 404)
    db.session.delete(record)
    db.session.commit()
    return "", 204


@app.route("/record", methods=["GET"])
@roles_required(*ROLES)
def get_records():
    try:
        filters = record_query.load(request.args.to_dict())
    except ValidationError as err:
        return validation_error(err.messages)

    if not filters:
        return error_response(
            "invalid_request",
            "At least one query parameter ('user_id' or 'category_id') "
            "is required for filtration",
            400,
        )

    if current_role() == ROLE_USER:
        user_id = filters.get("user_id")
        if user_id is not None and user_id != current_user_id():
            return error_response("not_found", f"User {user_id} not found", 404)
        filters["user_id"] = current_user_id()

    items = (
        RecordModel.query.filter_by(**filters).order_by(RecordModel.id).all()
    )
    return jsonify(record_out.dump(items, many=True)), 200


@app.cli.command("create-admin")
@click.option("--name", required=True)
@click.option("--password", prompt=True, hide_input=True)
def create_admin(name, password):
    if len(password) < 8:
        raise click.ClickException("Password must be at least 8 characters")
    if UserModel.query.filter_by(name=name).first() is not None:
        raise click.ClickException(f"User '{name}' already exists")
    user = UserModel(
        name=name, password_hash=hash_password(password), role=ROLE_ADMIN
    )
    db.session.add(user)
    db.session.commit()
    click.echo(f"Admin '{name}' created with id {user.id}")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
