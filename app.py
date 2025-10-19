from flask import Flask, render_template, request, jsonify, session, redirect, url_for, send_file
from werkzeug.utils import secure_filename
import sqlite3
import datetime
import os
import io
import cv2
import numpy as np
import qrcode
from base64 import b64encode
# Twilio SMS utility
from twilio.rest import Client

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'dev-secret-change-me')

# Database path
DB_FILE = 'database.db'

# Known faces directory
KNOWN_FACES_DIR = 'known_faces'

# Face detector (Haar cascade) and recognizer (LBPH)
face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
recognizer = None
label_map = {}  # id -> name

# Twilio credentials - set your values here or via environment variables
TWILIO_SID = os.environ.get('TWILIO_SID', 'your_twilio_account_sid')
TWILIO_AUTH = os.environ.get('TWILIO_AUTH', 'your_twilio_auth_token')
TWILIO_FROM = os.environ.get('TWILIO_FROM', 'your_twilio_phone_number')

def init_db():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    # students table stores id, name, filename
    c.execute('''CREATE TABLE IF NOT EXISTS students (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    filename TEXT
                )''')
    c.execute('''CREATE TABLE IF NOT EXISTS attendance (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_id INTEGER,
                    time_in TEXT,
                    time_out TEXT,
                    FOREIGN KEY(student_id) REFERENCES students(id)
                )''')
    # settings table for first-run flag / admin
    c.execute('''CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )''')
    conn.commit()
    # ensure additional student fields exist (safe migration)
    c.execute("PRAGMA table_info(students)")
    cols = [r[1] for r in c.fetchall()]
    extras = [
        ('roll_number', 'TEXT'),
        ('dob', 'TEXT'),
        ('class', 'TEXT'),
        ('section', 'TEXT'),
        ('college', 'TEXT'),
        ('parent_phone', 'TEXT')
    ]
    for col, ctype in extras:
        if col not in cols:
            try:
                c.execute(f"ALTER TABLE students ADD COLUMN {col} {ctype}")
            except Exception:
                pass
    conn.commit()
    conn.close()


def prepare_recognizer():
    """Load known faces from KNOWN_FACES_DIR, ensure students in DB, and train LBPH recognizer."""
    global recognizer, label_map
    images = []
    labels = []

    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()

    # ensure folder exists
    if not os.path.isdir(KNOWN_FACES_DIR):
        os.makedirs(KNOWN_FACES_DIR, exist_ok=True)

    for filename in os.listdir(KNOWN_FACES_DIR):
        if not (filename.lower().endswith('.jpg') or filename.lower().endswith('.png') or filename.lower().endswith('.jpeg')):
            continue
        name = os.path.splitext(filename)[0]
        # insert student if not exists
        c.execute('SELECT id FROM students WHERE name = ?', (name,))
        row = c.fetchone()
        if row:
            sid = row[0]
        else:
            c.execute('INSERT INTO students (name, filename) VALUES (?, ?)', (name, filename))
            sid = c.lastrowid
            conn.commit()

        filepath = os.path.join(KNOWN_FACES_DIR, filename)
        img = cv2.imread(filepath)
        if img is None:
            continue
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5)
        if len(faces) == 0:
            continue
        # take the first face
        (x, y, w, h) = faces[0]
        face_roi = gray[y:y+h, x:x+w]
        face_resized = cv2.resize(face_roi, (200, 200))
        images.append(face_resized)
        labels.append(sid)
        label_map[sid] = name

    conn.close()

    if images and labels:
        recognizer = cv2.face.LBPHFaceRecognizer_create()
        recognizer.train(images, np.array(labels))
    else:
        recognizer = None


def set_setting(key, value):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('REPLACE INTO settings (key, value) VALUES (?, ?)', (key, value))
    conn.commit()
    conn.close()


def get_setting(key):
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('SELECT value FROM settings WHERE key = ?', (key,))
    row = c.fetchone()
    conn.close()
    return row[0] if row else None


def match_face(image_bytes, confidence_threshold=80):
    """Return student_id if matched, else None."""
    if recognizer is None:
        return None

    file_bytes = np.frombuffer(image_bytes, np.uint8)
    img = cv2.imdecode(file_bytes, cv2.IMREAD_COLOR)
    if img is None:
        return None
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5)
    if len(faces) == 0:
        return None
    (x, y, w, h) = faces[0]
    face_roi = gray[y:y+h, x:x+w]
    try:
        face_resized = cv2.resize(face_roi, (200, 200))
    except Exception:
        return None

    label, confidence = recognizer.predict(face_resized)
    # LBPH: lower confidence means better match
    if confidence <= confidence_threshold:
        return int(label)
    return None


# Add parent_phone field to students table if not present
conn = sqlite3.connect(DB_FILE)
c = conn.cursor()
c.execute("PRAGMA table_info(students)")
cols = [r[1] for r in c.fetchall()]
if 'parent_phone' not in cols:
    c.execute("ALTER TABLE students ADD COLUMN parent_phone TEXT")
    conn.commit()
conn.close()

init_db()
prepare_recognizer()

# ensure admin PIN exists (default 1111)
if get_setting('admin_pin') is None:
    set_setting('admin_pin', '1111')


@app.route('/')
def index():
    # Get all students and their QR codes for display
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    print("[DEBUG] Fetching students from database")
    c.execute('SELECT id, name, roll_number, class, section FROM students ORDER BY name')
    rows = c.fetchall()
    print(f"[DEBUG] Found {len(rows)} students")
    students = []
    for row in rows:
        # Skip if no name
        if not row[1]:
            continue
        # Generate QR code
        qr = qrcode.QRCode(version=1, box_size=10, border=5)
        qr.add_data(str(row[0]))
        qr.make(fit=True)
        qr_img = qr.make_image(fill_color="black", back_color="white")
        
        # Convert QR code to base64
        img_bytes = io.BytesIO()
        qr_img.save(img_bytes, format='PNG')
        qr_code_b64 = b64encode(img_bytes.getvalue()).decode('utf-8')
        
        student = {
            'id': row[0],
            'name': row[1],
            'roll_number': row[2],
            'class': row[3],
            'section': row[4],
            'qr_code': qr_code_b64
        }
        students.append(student)
    conn.close()
    return render_template('index.html', students=students)


@app.route('/mark_in', methods=['POST'])
def mark_in():
    if 'image' not in request.files:
        return jsonify({'message': 'No image provided'}), 400
    file = request.files['image']
    sid = match_face(file.read())
    if sid is None:
        return jsonify({'message': 'Face not recognized'}), 400

    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    now = datetime.datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    c.execute('INSERT INTO attendance (student_id, time_in) VALUES (?, ?)', (sid, now))
    conn.commit()
    conn.close()
    return jsonify({'message': f'IN marked for ID {sid} at {now}.'})


@app.route('/mark_out', methods=['POST'])
def mark_out():
    if 'image' not in request.files:
        return jsonify({'message': 'No image provided'}), 400
    file = request.files['image']
    sid = match_face(file.read())
    if sid is None:
        return jsonify({'message': 'Face not recognized'}), 400

    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    now = datetime.datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    c.execute('UPDATE attendance SET time_out = ? WHERE student_id = ? AND time_out IS NULL', (now, sid))
    conn.commit()
    conn.close()
    return jsonify({'message': f'OUT marked for ID {sid} at {now}.'})


@app.route('/mark_qr', methods=['POST'])
def mark_qr():
    data = request.get_json()
    sid = data.get('student_id')
    if not sid:
        return jsonify({'message': 'Invalid ID'}), 400

    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    now = datetime.datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    c.execute('INSERT INTO attendance (student_id, time_in) VALUES (?, ?)', (sid, now))
    conn.commit()
    conn.close()
    return jsonify({'message': f'QR IN marked for ID {sid} at {now}.'})


@app.route('/api/is_setup')
def api_is_setup():
    val = get_setting('setup_done')
    return jsonify({'setup': bool(val)})


@app.route('/api/setup', methods=['POST'])
def api_setup():
    # Accepts multipart form: name, roll_number, dob, class, section, college, image
    if 'image' not in request.files:
        return jsonify({'message': 'No image uploaded'}), 400
    name = request.form.get('name')
    roll_number = request.form.get('roll_number')
    dob = request.form.get('dob')
    klass = request.form.get('class')
    section = request.form.get('section')
    college = request.form.get('college')
    if not name:
        return jsonify({'message': 'Name is required'}), 400

    file = request.files['image']
    os.makedirs(KNOWN_FACES_DIR, exist_ok=True)
    filename = secure_filename(f"{name}.jpg")
    path = os.path.join(KNOWN_FACES_DIR, filename)
    file.save(path)

    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('INSERT INTO students (name, filename, roll_number, dob, class, section, college) VALUES (?, ?, ?, ?, ?, ?, ?)',
              (name, filename, roll_number, dob, klass, section, college))
    conn.commit()
    conn.close()
    # retrain
    prepare_recognizer()
    set_setting('setup_done', '1')
    return jsonify({'message': 'Setup complete'})


@app.route('/get_attendance')
def get_attendance():
    # No PIN required for viewing attendance
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('''SELECT a.student_id, s.name, a.time_in, a.time_out
                 FROM attendance a JOIN students s ON a.student_id = s.id
                 ORDER BY a.id DESC''')
    data = c.fetchall()
    conn.close()
    return jsonify(data)


@app.route('/api/check_pin', methods=['POST'])
def api_check_pin():
    data = request.get_json() or {}
    pin = data.get('pin')
    if not pin:
        return jsonify({'valid': False}), 400
    ok = (pin == get_setting('admin_pin'))
    if ok:
        session['admin'] = True
    return jsonify({'valid': ok})


@app.route('/admin')
def admin_page():
    if not session.get('admin'):
        return redirect(url_for('index'))
    # Get list of students with their QR codes
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('SELECT id, name, roll_number, dob, class, section, college FROM students ORDER BY id DESC')
    students = []
    for row in c.fetchall():
        student = {
            'id': row[0],
            'name': row[1],
            'roll_number': row[2],
            'dob': row[3],
            'class': row[4],
            'section': row[5],
            'college': row[6],
            'qr_data': str(row[0])  # use student ID as QR data
        }
        # Generate QR code
        qr = qrcode.QRCode(version=1, box_size=10, border=5)
        qr.add_data(str(row[0]))
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        # Convert to base64 for embedding
        buffer = io.BytesIO()
        img.save(buffer, format='PNG')
        qr_b64 = b64encode(buffer.getvalue()).decode()
        student['qr_code'] = qr_b64
        students.append(student)
    conn.close()
    return render_template('admin.html', students=students)


@app.route('/admin/add_student', methods=['POST'])
def admin_add_student():
    if not session.get('admin'):
        return jsonify({'message': 'Unauthorized'}), 401
    name = request.form.get('name')
    roll_number = request.form.get('roll_number')
    dob = request.form.get('dob')
    klass = request.form.get('class')
    section = request.form.get('section')
    college = request.form.get('college')
    parent_phone = request.form.get('parent_phone')
    file = request.files.get('image')
    if not (name and file):
        return jsonify({'message': 'Missing name or image'}), 400
    os.makedirs(KNOWN_FACES_DIR, exist_ok=True)
    filename = secure_filename(f"{name}.jpg")
    path = os.path.join(KNOWN_FACES_DIR, filename)
    file.save(path)
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('INSERT INTO students (name, filename, roll_number, dob, class, section, college, parent_phone) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
              (name, filename, roll_number, dob, klass, section, college, parent_phone))
    conn.commit()
    conn.close()
    prepare_recognizer()
    return jsonify({'message': 'Student added'})


@app.route('/add_face', methods=['POST'])
def add_face():
    name = request.form.get('name')
    file = request.files.get('image')
    if not name or not file:
        return jsonify({'message': 'Missing name or image'}), 400
    # Save image to known_faces
    os.makedirs(KNOWN_FACES_DIR, exist_ok=True)
    filename = secure_filename(f"{name}.jpg")
    path = os.path.join(KNOWN_FACES_DIR, filename)
    file.save(path)
    # Add student to DB if not exists
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    c.execute('SELECT id FROM students WHERE name = ?', (name,))
    if not c.fetchone():
        c.execute('INSERT INTO students (name, filename) VALUES (?, ?)', (name, filename))
        conn.commit()
    conn.close()
    # Retrain recognizer
    prepare_recognizer()
    return jsonify({'message': 'Face added successfully'})


@app.route('/dashboard')
def dashboard():
    conn = sqlite3.connect(DB_FILE)
    c = conn.cursor()
    today = datetime.date.today().strftime('%Y-%m-%d')
    # Get all students with parent phone
    c.execute('SELECT id, name, parent_phone FROM students')
    students = c.fetchall()
    # Get today's attendance
    c.execute("SELECT student_id, time_in FROM attendance WHERE time_in LIKE ?", (today + '%',))
    attendance = c.fetchall()
    present_ids = set([row[0] for row in attendance])
    late_ids = set([row[0] for row in attendance if row[1][11:16] > '09:00'])  # after 9:00 AM
    absent_students = [s for s in students if s[0] not in present_ids]
    absent_ids = set([s[0] for s in absent_students])
    stats = {
        'present': len(present_ids),
        'absent': len(absent_ids),
        'late': len(late_ids),
        'total': len(students)
    }
    # Send SMS to parents of absent students
    for sid, name, phone in absent_students:
        if phone:
            send_sms(phone, f"Alert: Your child {name} is absent today.")
    conn.close()
    return render_template('dashboard.html', stats=stats)


def send_sms(to, message):
    try:
        client = Client(TWILIO_SID, TWILIO_AUTH)
        client.messages.create(body=message, from_=TWILIO_FROM, to=to)
    except Exception as e:
        print(f"SMS failed to {to}: {e}")


if __name__ == '__main__':
    print("=== Flask app starting ===")
    try:
        print("Initializing database...")
        init_db()
        print("Preparing recognizer...")
        prepare_recognizer()
        print("Starting server on http://localhost:3000")
        app.run(host='localhost', port=3000, debug=True)
    except Exception as e:
        print(f"Error starting server: {e}")
        import traceback
        traceback.print_exc()
