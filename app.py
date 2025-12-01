# Required: pip install flask pymongo qrcode pillow pyzbar
from flask import Flask, render_template, request, redirect, url_for, session, send_file, flash
from pymongo import MongoClient
import qrcode
import base64
from io import BytesIO
from PIL import Image

# Safe import for pyzbar (QR code)
try:
    from pyzbar.pyzbar import decode
except Exception:
    # DLL missing => fallback: no real QR decode
    def decode(*args, **kwargs):
        return []



import datetime
from bson.objectid import ObjectId

app = Flask(__name__)
app.secret_key = 'your_secret_key_here'

# MongoDB Atlas connection (replace with your actual URI and DB name)
MONGO_URI = 'mongodb+srv://gnana1313:Gnana1212@dbs.8wngtib.mongodb.net/?retryWrites=true&w=majority&appName=DBs'
DB_NAME = 'attendance_system'

client = MongoClient(MONGO_URI)
db = client[DB_NAME]

# Collections
signup_requests = db['signup_requests']
students = db['students']
qr_codes = db['qr_codes']
attendance = db['attendance']

# --- Routes will be added here ---

@app.route('/')
def home():
    return render_template('home.html', year=datetime.datetime.now().year)

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    message = None
    if request.method == 'POST':
        rollno = request.form['rollno']
        name = request.form['name']
        class_ = request.form['class']
        branch = request.form['branch']
        mobile = request.form['mobile']
        password = request.form['password']
        # Check if already requested or exists
        if signup_requests.find_one({'rollno': rollno}) or students.find_one({'rollno': rollno}):
            message = 'Signup request or account already exists.'
        else:
            signup_requests.insert_one({
                'rollno': rollno,
                'name': name,
                'class': class_,
                'branch': branch,
                'mobile': mobile,
                'password': password
            })
            message = 'Signup request sent. Wait for admin approval.'
    return render_template('signup.html', message=message)

@app.route('/login', methods=['GET', 'POST'])
def login():
    message = None
    if request.method == 'POST':
        login_type = request.form.get('login_type')
        if login_type == 'student':
            rollno = request.form['rollno']
            password = request.form['password']
            student = students.find_one({'rollno': rollno, 'password': password})
            if student:
                session['user'] = rollno
                session['role'] = 'student'
                return redirect(url_for('dashboard'))
            else:
                message = 'Invalid credentials or not approved.'
        elif login_type == 'admin':
            username = request.form['username']
            password = request.form['password']
            if username == 'admin' and password == '123456':
                session['user'] = 'admin'
                session['role'] = 'admin'
                return redirect(url_for('admin_dashboard'))
            else:
                message = 'Invalid admin credentials.'
    return render_template('login.html', message=message)

def login_required_student(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user' not in session or session.get('role') != 'student':
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

@app.route('/dashboard')
@login_required_student
def dashboard():
    rollno = session['user']
    student = students.find_one({'rollno': rollno})
    student_name = student['name'] if student else ''
    return render_template('dashboard.html', student_name=student_name)

@app.route('/dashboard/profile')
@login_required_student
def profile():
    rollno = session['user']
    student = students.find_one({'rollno': rollno})
    return render_template('profile.html', student=student)

@app.route('/dashboard/download_qr')
@login_required_student
def download_qr():
    rollno = session['user']
    qr_doc = qr_codes.find_one({'rollno': rollno})
    if qr_doc:
        qr_base64 = qr_doc['qr_base64']
    else:
        # Generate QR code and store
        qr_img = qrcode.make(rollno)
        buffered = BytesIO()
        qr_img.save(buffered, format="PNG")
        qr_base64 = base64.b64encode(buffered.getvalue()).decode()
        qr_codes.insert_one({'rollno': rollno, 'qr_base64': qr_base64})
    student = students.find_one({'rollno': rollno})
    return render_template('download_qr.html', qr_base64=qr_base64, student=student)

@app.route('/dashboard/mark_attendance', methods=['GET', 'POST'])
@login_required_student
def mark_attendance():
    message = None
    success = False
    rollno = session['user']
    now = datetime.datetime.now()
    slot = None
    slot_enabled = False

    # ✅ Time slots (corrected)
    if datetime.time(8, 0) <= now.time() <= datetime.time(10, 0):
        slot = 'Morning'
        slot_enabled = True
    elif datetime.time(12, 30) <= now.time() <= datetime.time(14, 30):
        slot = 'Afternoon'
        slot_enabled = True

    if request.method == 'POST':

        if not slot_enabled:
            message = 'Attendance can only be marked during the allowed time slots.'

        elif 'qr_image' not in request.files:
            message = 'No file uploaded.'

        else:
            file = request.files['qr_image']

            try:
                # ✅ Just validate that it’s an image
                img = Image.open(file.stream)

                # ✅ DEMO MODE: Accept image as valid QR
                today = now.strftime('%Y-%m-%d')

                # ✅ Check if already marked
                if attendance.find_one({'rollno': rollno, 'date': today, 'slot': slot}):
                    message = 'Attendance already marked for this slot.'
                else:
                    attendance.insert_one({
                        'rollno': rollno,
                        'date': today,
                        'slot': slot
                    })
                    message = 'Attendance marked.'
                    success = True

            except Exception as e:
                message = 'Invalid image.'

    return render_template(
        'mark_attendance.html',
        message=message,
        success=success,
        slot_enabled=slot_enabled
    )


@app.route('/dashboard/attendance_directory')
@login_required_student
def attendance_directory():
    rollno = session['user']
    records = []
    today = datetime.datetime.now().strftime('%Y-%m-%d')
    # Get all sessions for this student
    for att in attendance.find({'rollno': rollno}).sort('date', -1):
        records.append({
            'date': att['date'],
            'slot': att['slot'],
            'status': 'Marked'
        })
    # Optionally, could show not marked slots as well
    return render_template('attendance_directory.html', attendance_records=records)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('home'))

def login_required_admin(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user' not in session or session.get('role') != 'admin':
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

@app.route('/admin_dashboard')
@login_required_admin
def admin_dashboard():
    return render_template('admin_dashboard.html')

@app.route('/admin/requests', methods=['GET', 'POST'])
@login_required_admin
def admin_requests():
    message = None
    if request.method == 'POST':
        rollno = request.form['rollno']
        action = request.form['action']
        req = signup_requests.find_one({'rollno': rollno})
        if req:
            if action == 'approve':
                students.insert_one({
                    'rollno': req['rollno'],
                    'name': req['name'],
                    'class': req['class'],
                    'branch': req['branch'],
                    'mobile': req['mobile'],
                    'password': req['password']
                })
                signup_requests.delete_one({'rollno': rollno})
                message = f"Approved {rollno}."
            elif action == 'reject':
                signup_requests.delete_one({'rollno': rollno})
                message = f"Rejected {rollno}."
    requests_list = list(signup_requests.find())
    return render_template('admin_requests.html', requests=requests_list, message=message)

@app.route('/admin/attendance')
@login_required_admin
def admin_attendance():
    filter_rollno = request.args.get('rollno', '').strip()
    filter_date = request.args.get('date', '').strip()
    # Calculate total sessions as (number of days completed in this month) * 2
    now = datetime.datetime.now()
    days_completed = now.day
    total_sessions = days_completed * 2
    student_list = list(students.find())
    attendance_table = []
    session_query = {}
    if filter_date:
        session_query['date'] = filter_date
        # If filtering by date, total_sessions should be 2 (for that day)
        total_sessions = 2
    for student in student_list:
        rollno = student['rollno']
        name = student['name']
        if filter_rollno and filter_rollno != rollno:
            continue
        attended = attendance.count_documents({'rollno': rollno, **session_query})
        if total_sessions > 0:
            percent = round((attended / total_sessions) * 100, 2)
        else:
            percent = 0.0
        attendance_table.append({
            'rollno': rollno,
            'name': name,
            'total_sessions': total_sessions,
            'sessions_attended': attended,
            'attendance_percent': percent
        })
    return render_template('admin_attendance.html', attendance_table=attendance_table, filter_rollno=filter_rollno, filter_date=filter_date, students=student_list)

if __name__ == '__main__':
    app.run(debug=True) 