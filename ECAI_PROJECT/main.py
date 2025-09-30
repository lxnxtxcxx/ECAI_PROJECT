from flask import Flask, request, jsonify
from flask_cors import CORS
from pymongo import MongoClient
from datetime import datetime
from pydantic import BaseModel, Field
from typing import Optional
from bson import ObjectId
from dateutil import parser  # ✅ more flexible date parsing
import os

app = Flask(__name__)
CORS(app)  # allow cross-origin (for dev/testing)

MONGO_URI = os.getenv(
    "MONGO_URI",
    "mongodb+srv://admin:admin@cluster0.2yjy7ov.mongodb.net/?retryWrites=true&w=majority&appName=Cluster0"
)
client = MongoClient(MONGO_URI)
db = client["mydatabase"]
customers_collection = db["customers"]
cases_collection = db["cases"]

# ===== Models =====
class Customers(BaseModel):
    id: Optional[str] = Field(None, alias="_id")
    first_name: str
    last_name: str
    phone_number: str
    email_address: str
    country: str
    product: str
    service_serial_number: str
    license_type: str
    customer_type: str
    support_type: str
    service_type: str

    class Config:
        allow_population_by_field_name = True
        json_encoders = {datetime: lambda v: v.isoformat()}


class Case(BaseModel):
    id: Optional[str] = Field(None, alias="_id")
    customer_id: str
    case_title: str
    description: str
    case_origin: str
    hotline_origin: str
    status: str
    sub_status: str
    created_on: datetime
    resolution_date: Optional[datetime] = None
    owner: str
    case_number: Optional[str] = None  # ✅ added field

    class Config:
        allow_population_by_field_name = True
        json_encoders = {datetime: lambda v: v.isoformat()}


# ===== Helpers =====
def convert_ids(obj):
    if isinstance(obj, list):
        return [convert_ids(item) for item in obj]
    if isinstance(obj, dict):
        new = {}
        for k, v in obj.items():
            if isinstance(v, ObjectId):
                new[k] = str(v)
            else:
                new[k] = convert_ids(v)
        return new
    return obj


def case_from_dict(d: dict) -> dict:
    d.pop("_id", None)

    if "created_on" in d and isinstance(d["created_on"], str):
        d["created_on"] = parser.parse(d["created_on"])
    else:
        d["created_on"] = datetime.utcnow()

    if "resolution_date" in d and d["resolution_date"]:
        if isinstance(d["resolution_date"], str):
            d["resolution_date"] = parser.parse(d["resolution_date"])
    else:
        d["resolution_date"] = None

    return d


# ✅ Only keep the daily sequential generator
def generate_case_number():
    # Count ALL cases in collection
    count_all = cases_collection.count_documents({})
    
    # Next sequence = total count + 1
    sequence = str(count_all + 1).zfill(6)  # zero-padded, e.g. 000001

    return f"TM-{sequence}"

# ===== Routes =====
@app.route("/getCustomer", methods=["POST"])
def get_customer_data():
    data = request.json
    customer = customers_collection.find_one({
        "$or": [
            {"email_address": data["email"].lower()},
            {"service_serial_number": data["sNumber"]}
        ]
    })
    return jsonify(convert_ids(customer)), 200


@app.route("/createCustomer", methods=["POST"])
def create_customer():
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid JSON"}), 400

        customer_obj = Customers(**data)
        customer_dict = customer_obj.dict(by_alias=True, exclude_none=True)
        result = customers_collection.insert_one(customer_dict)
        return jsonify({"inserted_id": str(result.inserted_id)}), 201

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/createCase", methods=["POST"])
def create_case():
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid JSON"}), 400

        case_obj = Case(**data)
        case_dict = case_obj.dict(by_alias=True, exclude_none=True)
        case_dict = case_from_dict(data)
        if "created_on" in case_dict:
            case_dict.pop("created_on")

        # ✅ Only generate if frontend didn’t send one
        if not case_dict.get("case_number"):
            case_dict["case_number"] = generate_case_number()

        try:
            case_dict["customer_id"] = ObjectId(case_dict["customer_id"])
        except Exception:
            return jsonify({"error": "Invalid customer_id format"}), 400

        result = cases_collection.insert_one(case_dict)
        return jsonify({
            "inserted_id": str(result.inserted_id),
            "case_number": case_dict["case_number"]
        }), 201

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/cases/<case_id>", methods=["GET"])
def get_case(case_id):
    try:
        obj = cases_collection.find_one({"_id": ObjectId(case_id)})
        if not obj:
            return jsonify({"error": "Case not found"}), 404
        return jsonify(convert_ids(obj)), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/getCustomerById/<customer_id>", methods=["GET"])
def get_customer_by_id(customer_id):
    try:
        obj = customers_collection.find_one({"_id": ObjectId(customer_id)})
        if not obj:
            return jsonify({"error": "Customer not found"}), 404
        return jsonify(convert_ids(obj)), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/getCasesByCustomer/<customer_id>", methods=["GET"])
def get_cases_by_customer(customer_id):
    try:
        cursor = cases_collection.find({"customer_id": ObjectId(customer_id)})
        return jsonify(convert_ids(list(cursor))), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/getCases", methods=["GET"])
def get_cases():
    try:
        cursor = cases_collection.find({})
        return jsonify(convert_ids(list(cursor))), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/generateCaseNumber", methods=["GET"])
def generate_case_number_api():
    return jsonify({"case_number": generate_case_number()}), 200


@app.route("/updateCase/<case_id>", methods=["PUT"])
def update_case(case_id):
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid JSON"}), 400

        case_dict = case_from_dict(data)

        if "customer_id" in case_dict and case_dict["customer_id"]:
            try:
                if not isinstance(case_dict["customer_id"], ObjectId):
                    case_dict["customer_id"] = ObjectId(str(case_dict["customer_id"]))
            except Exception:
                return jsonify({"error": "Invalid customer_id format"}), 400

        result = cases_collection.update_one(
            {"_id": ObjectId(case_id)},
            {"$set": case_dict}
        )

        if result.matched_count == 0:
            return jsonify({"error": "Case not found"}), 404

        return jsonify({
            "matched_count": result.matched_count,
            "modified_count": result.modified_count
        }), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)
