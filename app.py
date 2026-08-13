import os
from app import app
from flask import Flask, render_template, request, redirect, session
from db import Base, engine, SessionLocal
import models
from ai import analyze_resume
import PyPDF2
import docx
import json

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "change-this-before-production")
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

ALLOWED_EXTENSIONS = {"pdf", "docx"}

Base.metadata.create_all(bind=engine)


@app.errorhandler(413)
def file_too_large(_error):
    return "The uploaded file is too large. Maximum size is 10 MB.", 413


# ----Home----

@app.route('/')
def home():
    if "user" in session:
        return redirect("/dashboard")
    return redirect ("/login")


# ----SIGN UP

@app.route("/signup", methods=["GET", "POST"])
def signup():
    db = SessionLocal()
    try:
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password")

            if not email or not password:
                return "Email and password are required.", 400
            if len(password) < 6:
                return "Password must be at least 6 characters.", 400

            existing_user = db.query(models.User).filter_by(email=email).first()
            if existing_user:
                return "User already exists"

            user = models.User(email=email, password=password)
            try:
                db.add(user)
                db.commit()
            except Exception:
                db.rollback()
                return "Could not create the account. Please try again.", 500
            return redirect("/login")

        return render_template("signup.html")
    finally:
        db.close()


#----LOGIN

@app.route("/login", methods=["GET", "POST"])
def login():
    db = SessionLocal()
    try:
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password")

            if not email or not password:
                return "Email and password are required.", 400

            user = db.query(models.User).filter_by(email=email, password=password).first()

            if user:
                session["user"] = user.email
                return redirect("/dashboard")
            return "Invalid credentials"

        return render_template("login.html")
    finally:
        db.close()


#-----DASHBOARD    

@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    if "user" not in session:
        return redirect("/login")
    
    result = None

    if request.method == "POST":
        user_goal = request.form.get("role", "").strip()
        # Accept the current template's field name as well as the corrected one.
        resume_text = (request.form.get("resume") or request.form.get("resyme") or "").strip()
        
        file = request.files.get("file")
        
        
        # file handling
        
        if file and file.filename:
            extension = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
            if extension not in ALLOWED_EXTENSIONS:
                result = {"error": "Please upload a PDF or DOCX file."}
            elif extension == "pdf":
                try:
                    pdf_reader = PyPDF2.PdfReader(file)
                    text = ""
                    for page in pdf_reader.pages:
                        text += page.extract_text() or ""
                    resume_text = text
                except Exception as e: 
                    result = {"error": f"PDF error: {str(e)}"}  
            elif extension == "docx":
                try:
                    doc = docx.Document(file)
                    text = ""
                    for para in doc.paragraphs:
                        text += para.text +"\n"
                    resume_text = text
                except Exception as e:
                    result = {"error": f"DOCX error: {str(e)}"}
                        
        if not resume_text and result is None:
            result = {"error": "Paste a resume or upload a PDF/DOCX file."}
        elif not user_goal and result is None:
            result = {"error": "Please enter your target role."}
        elif resume_text and user_goal and result is None:
            try:
                result = analyze_resume(resume_text, user_goal)

                if result.get("error"):
                    return render_template(
                        "dashboard.html", user=session["user"], result=result
                    )

                # Save the completed analysis to the user's history.
                db = SessionLocal()
                try:
                    user = db.query(models.User).filter_by(email=session["user"]).first()
                    if user is None:
                        session.pop("user", None)
                        return redirect("/login")

                    report = models.Reports(
                        user_id=user.id,
                        resume_text=resume_text,
                        result=json.dumps(result)
                    )
                    db.add(report)
                    db.commit()
                except Exception:
                    db.rollback()
                    raise
                finally:
                    db.close()

            except Exception as e:
                result = {"error": f"AI error: {str(e)}"}
    
    return render_template(
        "dashboard.html",
        user=session["user"],
        result=result
    )
        
#-----History

@app.route("/history")
def history():
    if "user" not in session:
        return redirect("/login")
    
    db = SessionLocal()
    try:
        user = db.query(models.User).filter_by(email=session["user"]).first()
        if user is None:
            session.pop("user", None)
            return redirect("/login")

        reports = db.query(models.Reports).filter_by(user_id=user.id).all()

        # Convert JSON strings into dictionaries for the template.
        parsed_reports = []
        for report in reports:
            try:
                parsed_result = json.loads(report.result)
            except (TypeError, json.JSONDecodeError):
                parsed_result = {}

            parsed_reports.append({
                "resume": report.resume_text,
                "result": parsed_result
            })

        return render_template("history.html", reports=parsed_reports)
    finally:
        db.close()
    
        
        
        
#-----logout         

@app.route("/logout")
def logout():
    session.pop("user",None)
    return redirect("/login") 
 
        

if __name__ == '__main__':
    app.run(debug=True)
