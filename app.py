from flask import Flask, render_template, request, redirect, url_for, send_file, flash
import os
from utils.msg_utils import read_msg, create_msg

# -------------------------------------------------
# Flask App Setup
# -------------------------------------------------
app = Flask(__name__)
app.secret_key = "secure_key_123"

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Only one configuration line — upload folder
app.config["UPLOAD_FOLDER"] = UPLOAD_DIR


# -------------------------------------------------
# Routes
# -------------------------------------------------
@app.route("/")
def index():
    """Main upload page"""
    return render_template("index.html", title="Upload Email File")


@app.route("/upload", methods=["POST"])
def upload_msg():
    """Upload and parse .msg file"""
    file = request.files.get("msgfile")
    if not file or not file.filename.lower().endswith(".msg"):
        flash("Please upload a valid .msg file")
        return redirect(url_for("index"))

    filepath = os.path.join(app.config["UPLOAD_FOLDER"], file.filename)
    file.save(filepath)

    msg_data = read_msg(filepath)

    # Save body into a separate text file for editing
    body_file = os.path.join(app.config["UPLOAD_FOLDER"], f"body_{file.filename}.txt")
    with open(body_file, "w", encoding="utf-8") as f:
        f.write(msg_data["body"] or "")

    msg_data["body_file"] = body_file

    return render_template(
        "editor.html",
        data=msg_data,
        filename=file.filename,
        title="Edit Email Metadata",
    )


@app.route("/save", methods=["POST"])
def save_msg():
    """Save updated email as .eml"""
    filename = request.form["filename"]
    body_path = os.path.join(app.config["UPLOAD_FOLDER"], f"body_{filename}.txt")

    if not os.path.exists(body_path):
        flash("Body text file not found")
        return redirect(url_for("index"))

    with open(body_path, "r", encoding="utf-8") as f:
        body_text = f.read()

    updated_data = {
        "subject": request.form.get("subject", ""),
        "sender": request.form.get("sender", ""),
        "to": request.form.get("to", ""),
        "date": request.form.get("date", ""),
        "body": body_text,
    }

    new_filename = create_msg(updated_data, filename)

    return render_template(
        "result.html",
        filename=new_filename,
        data=updated_data,
        title="Mail Saved",
    )


@app.route("/download/<path:filename>")
def download(filename):
    """Download any saved file (body or .eml)"""
    path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    if not os.path.exists(path):
        flash("File not found")
        return redirect(url_for("index"))
    return send_file(path, as_attachment=True)


# -------------------------------------------------
# Run App
# -------------------------------------------------
if __name__ == "__main__":
    from werkzeug.serving import WSGIRequestHandler
    WSGIRequestHandler.protocol_version = "HTTP/1.1"
    app.run(debug=True, port=5000)
