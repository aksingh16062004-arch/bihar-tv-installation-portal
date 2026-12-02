import os, csv, io, sqlite3, secrets
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

BASE=os.path.dirname(os.path.abspath(__file__))
DB=os.path.join(BASE,"data.sqlite3")
UPLOAD=os.path.join(BASE,"uploads")
os.makedirs(UPLOAD, exist_ok=True)

app=Flask(__name__, template_folder=".")
app.secret_key=os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["MAX_CONTENT_LENGTH"]=8*1024*1024
ALLOWED={"jpg","jpeg","png","webp"}

DISTRICTS=["Araria","Arwal","Aurangabad","Banka","Begusarai","Bhagalpur","Bhojpur","Buxar","Darbhanga","East Champaran","Gaya","Gopalganj","Jamui","Jehanabad","Kaimur","Katihar","Khagaria","Kishanganj","Lakhisarai","Madhepura","Madhubani","Munger","Muzaffarpur","Nalanda","Nawada","Patna","Purnia","Rohtas","Saharsa","Samastipur","Saran","Sheikhpura","Sheohar","Sitamarhi","Siwan","Supaul","Vaishali","West Champaran"]

def db():
    c=sqlite3.connect(DB)
    c.row_factory=sqlite3.Row
    return c

def init_db():
    c=db()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      username TEXT UNIQUE NOT NULL,
      password_hash TEXT NOT NULL,
      name TEXT NOT NULL,
      mobile TEXT,
      role TEXT NOT NULL CHECK(role IN ('owner','staff')),
      active INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS installations(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      school_name TEXT NOT NULL,
      udise TEXT NOT NULL,
      address TEXT NOT NULL,
      district TEXT NOT NULL,
      staff_id INTEGER NOT NULL,
      installed_at TEXT NOT NULL,
      FOREIGN KEY(staff_id) REFERENCES users(id)
    );
    CREATE TABLE IF NOT EXISTS tvs(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      installation_id INTEGER NOT NULL,
      tv_no INTEGER NOT NULL,
      serial_no TEXT NOT NULL,
      photo_path TEXT,
      FOREIGN KEY(installation_id) REFERENCES installations(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS payments(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      staff_id INTEGER NOT NULL,
      paid_amount INTEGER NOT NULL DEFAULT 0,
      paid_at TEXT,
      note TEXT,
      UNIQUE(staff_id),
      FOREIGN KEY(staff_id) REFERENCES users(id)
    );
    """)
    if c.execute("SELECT COUNT(*) FROM users").fetchone()[0]==0:
        c.execute("INSERT INTO users(username,password_hash,name,mobile,role) VALUES(?,?,?,?,?)",
                  ("owner",generate_password_hash("ChangeMe123!"),"Owner","", "owner"))
        c.execute("INSERT INTO users(username,password_hash,name,mobile,role) VALUES(?,?,?,?,?)",
                  ("staff",generate_password_hash("ChangeMe123!"),"Field Staff","", "staff"))
    c.commit(); c.close()

def login_required(role=None):
    def deco(fn):
        @wraps(fn)
        def wrapped(*a,**kw):
            if not session.get("user_id"):
                return redirect(url_for("login"))
            if role and session.get("role")!=role:
                return "Forbidden",403
            return fn(*a,**kw)
        return wrapped
    return deco

def valid_file(f):
    return f and f.filename and "." in f.filename and f.filename.rsplit(".",1)[1].lower() in ALLOWED

@app.context_processor
def ctx():
    return {"districts":DISTRICTS, "user_name":session.get("name"), "role":session.get("role")}

@app.route("/")
def home():
    return redirect(url_for("dashboard") if session.get("user_id") else url_for("login"))

@app.route("/login",methods=["GET","POST"])
def login():
    if request.method=="POST":
        u=request.form.get("username","").strip()
        p=request.form.get("password","")
        c=db(); user=c.execute("SELECT * FROM users WHERE username=? AND active=1",(u,)).fetchone(); c.close()
        if user and check_password_hash(user["password_hash"],p):
            session.clear(); session["user_id"]=user["id"];session["role"]=user["role"];session["name"]=user["name"]
            return redirect(url_for("dashboard"))
        flash("Invalid username or password.","error")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear(); return redirect(url_for("login"))

@app.route("/dashboard")
@login_required()
def dashboard():
    c=db()
    if session["role"]=="staff":
        rows=c.execute("""SELECT i.*,COUNT(t.id) tv_count FROM installations i
                          LEFT JOIN tvs t ON t.installation_id=i.id
                          WHERE i.staff_id=? GROUP BY i.id ORDER BY i.id DESC""",(session["user_id"],)).fetchall()
        c.close(); return render_template("staff.html",rows=rows)
    rows=c.execute("""SELECT i.*,u.name staff_name,u.mobile,COUNT(t.id) tv_count
                      FROM installations i JOIN users u ON u.id=i.staff_id
                      LEFT JOIN tvs t ON t.installation_id=i.id
                      GROUP BY i.id ORDER BY i.id DESC""").fetchall()
    total_tvs=sum(r["tv_count"] for r in rows)
    staff_pay=total_tvs*500; revenue=total_tvs*700
    c.close()
    return render_template("owner.html",rows=rows,total_schools=len({r["udise"] for r in rows}),
                           total_tvs=total_tvs,revenue=revenue,staff_pay=staff_pay,profit=revenue-staff_pay)

@app.route("/install",methods=["GET","POST"])
@login_required("staff")
def install():
    if request.method=="POST":
        school=request.form.get("school_name","").strip()
        udise=request.form.get("udise","").strip()
        address=request.form.get("address","").strip()
        district=request.form.get("district","")
        serials=[request.form.get("serial1","").strip(),request.form.get("serial2","").strip()]
        serials=[x for x in serials if x]
        if not all([school,udise,address,district]) or not serials or district not in DISTRICTS:
            flash("School, UDISE, address, district aur kam se kam 1 TV serial required hai.","error")
            return render_template("install.html")
        c=db()
        cur=c.execute("INSERT INTO installations(school_name,udise,address,district,staff_id,installed_at) VALUES(?,?,?,?,?,?)",
                      (school,udise,address,district,session["user_id"],datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        iid=cur.lastrowid
        for idx,serial in enumerate(serials,1):
            f=request.files.get(f"photo{idx}")
            path=None
            if valid_file(f):
                ext=f.filename.rsplit(".",1)[1].lower()
                name=f"{iid}_{idx}_{secrets.token_hex(8)}.{ext}"
                f.save(os.path.join(UPLOAD,name)); path=name
            c.execute("INSERT INTO tvs(installation_id,tv_no,serial_no,photo_path) VALUES(?,?,?,?)",(iid,idx,serial,path))
        c.commit();c.close()
        flash("Installation successfully submitted.","ok")
        return redirect(url_for("dashboard"))
    return render_template("install.html")

@app.route("/payments",methods=["POST"])
@login_required("owner")
def payments():
    staff_id=int(request.form["staff_id"]); paid=max(0,int(request.form.get("paid_amount",0)))
    c=db()
    tvs=c.execute("SELECT COUNT(*) FROM tvs t JOIN installations i ON i.id=t.installation_id WHERE i.staff_id=?",(staff_id,)).fetchone()[0]
    maxpay=tvs*500
    if paid>maxpay:
        flash(f"Paid amount ₹{paid} maximum payable ₹{maxpay} se zyada hai.","error")
    else:
        c.execute("""INSERT INTO payments(staff_id,paid_amount,paid_at,note) VALUES(?,?,?,?)
                     ON CONFLICT(staff_id) DO UPDATE SET paid_amount=excluded.paid_amount,paid_at=excluded.paid_at,note=excluded.note""",
                  (staff_id,paid,datetime.now().strftime("%Y-%m-%d %H:%M:%S"),request.form.get("note","")))
        c.commit(); flash("Payment updated.","ok")
    c.close(); return redirect(url_for("dashboard"))

@app.route("/photos/<name>")
@login_required()
def photo(name):
    return send_file(os.path.join(UPLOAD,secure_filename(name)))

@app.route("/export.csv")
@login_required("owner")
def export_csv():
    c=db(); rows=c.execute("""SELECT i.school_name,i.udise,i.address,i.district,u.name staff,u.mobile,
                              t.tv_no,t.serial_no,i.installed_at
                              FROM installations i JOIN users u ON u.id=i.staff_id
                              JOIN tvs t ON t.installation_id=i.id ORDER BY i.id DESC""").fetchall();c.close()
    out=io.StringIO(); w=csv.writer(out)
    w.writerow(["School Name","UDISE","Address","District","Staff","Mobile","TV No","Serial No","Installed At"])
    for r in rows:w.writerow(list(r))
    return send_file(io.BytesIO(out.getvalue().encode("utf-8-sig")),mimetype="text/csv",as_attachment=True,download_name="bihar_tv_installations.csv")

@app.route("/api/summary")
@login_required("owner")
def summary():
    c=db()
    n=c.execute("SELECT COUNT(*) FROM tvs").fetchone()[0]; c.close()
    return jsonify({"tvs":n,"revenue":n*700,"staff_pay":n*500,"profit":n*200})

if __name__=="__main__":
    init_db()
    app.run(host="0.0.0.0",port=int(os.environ.get("PORT","5000")))
