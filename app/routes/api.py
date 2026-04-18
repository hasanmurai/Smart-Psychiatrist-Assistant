# app/routes/api.py

from collections import Counter
from datetime import timedelta
import datetime
import logging
import math
import os
import shutil
import tempfile
from typing import List, Optional
import cv2
from fastapi import APIRouter, File, Request, HTTPException, Depends, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session
from ..models.user_model import Patient, SessionLocal, User, Token, Session as SessionModel
from ..schema.user_schema import PatientCreate, PatientResponse, PatientSearch, PatientUpdate, PatientsListResponse, SessionCreate, SessionResponse, UserCreate, UserResponse, UserLog, UserUpdate
from ..processing.utils import SECRET_KEY, create_access_token, get_password_hash, verify_password

from deepface import DeepFace

router = APIRouter()

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/login")

# Initialize logger
logger = logging.getLogger(__name__)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

class TokenValidator(HTTPBearer):
    def __init__(self, auto_error: bool = True):
        super(TokenValidator, self).__init__(auto_error=auto_error)

    async def __call__(self, request: Request, db: Session = Depends(get_db)):
        credentials: Optional[HTTPAuthorizationCredentials] = await super(TokenValidator, self).__call__(request)

        if not credentials:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
                headers={"WWW-Authenticate": "Bearer"},
            )

        token = credentials.credentials
        db_token = db.query(Token).filter(Token.token == token).first()

        if not db_token:
           
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid or logged out token")

        try:
            
            payload = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
            

        except JWTError as e:
            logger.error(f"JWT Error: {e}")
            
            db.delete(db_token)
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Expired or invalid token",
                headers={"WWW-Authenticate": "Bearer"},
            )

        request.state.user_id = db_token.user_id
        return db_token

token_validator = TokenValidator() 

@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(user: UserCreate, db: Session = Depends(get_db)):
    db_user_by_username = db.query(User).filter(User.username == user.username).first()
    if db_user_by_username:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Username already registered")

    db_user_by_email = db.query(User).filter(User.email == user.email).first()
    if db_user_by_email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")

    hashed_password = get_password_hash(user.password)
    db_user = User(username=user.username, email=user.email, hashed_password=hashed_password)
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user


@router.get("/users/me", response_model=UserResponse)
def read_users_me(token: Token = Depends(token_validator), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == token.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user
          
def setup_user_directories(user):
    base_dir = 'Doctors'
    user_dir = os.path.join(base_dir, str(user.username))
    patient_dir = os.path.join(user_dir, "Patients")
    
    if not os.path.exists(user_dir):  # Check if the user directory already exists
        os.makedirs(user_dir, exist_ok=True)
        os.makedirs(patient_dir, exist_ok=True)
        print(f"User directory created at: {user_dir}")
    else:
        print(f"User directory already exists at: {user_dir}")


@router.post("/login", response_model=dict)
def login_for_access_token(cred:UserLog , db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == cred.email).first()
    if not user or not verify_password(cred.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    setup_user_directories(user)
    access_token = create_access_token(data={"user_id": user.id})
    
    db_token = Token(user_id=user.id, token=access_token)
    db.add(db_token)
    db.commit()
    db.refresh(db_token)    
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/logout")
def logout(token: Token = Depends(token_validator), db: Session = Depends(get_db)):
    db.delete(token)
    db.commit()
    return {"message": "Logged out successfully"}



@router.patch("/users/edit", response_model=UserResponse)
def update_user_info(
    user_update: UserUpdate,
    db: Session = Depends(get_db),
    token: Token = Depends(token_validator)
):
   
    user = db.query(User).filter(User.id == token.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    update_data = user_update.dict(exclude_unset=True)

    if "username" in update_data:
        new_username = update_data["username"]
        username_exists = db.query(User).filter(User.username == new_username, User.id != user.id).first()
        if username_exists:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This username is already registered to another account."
            )

    if "email" in update_data:
        new_email = update_data["email"]
        email_exists = db.query(User).filter(User.email == new_email, User.id != user.id).first()
        if email_exists:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This email address is already registered to another account."
            )

    for key, value in update_data.items():
        setattr(user, key, value)

    db.add(user)
    db.commit()
    db.refresh(user)

    return user



@router.post("/patients/add", response_model=PatientResponse, status_code=status.HTTP_201_CREATED)
def add_patient(patient: PatientCreate, token: Token = Depends(token_validator), db: Session = Depends(get_db)):

    user = db.query(User).filter(User.id == token.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    
    if not os.path.exists(f'Doctors/{user.username}/Patients/{patient.patient_name}'):
        os.makedirs(f'Doctors/{user.username}/Patients/{patient.patient_name}')
    
    db_patient = Patient(
        patient_name = patient.patient_name, user_id = user.id, date_of_birth=patient.date_of_birth,
          address = patient.address, contact = patient.contact, gender = patient.gender)
    db.add(db_patient)
    db.commit()
    db.refresh(db_patient)
    return db_patient




@router.get("/patients",response_model=List[PatientsListResponse])
def get_patients_for_doctor(token: Token = Depends(token_validator), db: Session = Depends(get_db)):

    user = db.query(User).filter(User.id == token.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail=f"Doctor not found")
    
    patients = db.query(Patient).filter(Patient.user_id == user.id).all()

    return patients



@router.get("/patients/search", response_model=List[PatientResponse])
def patient_search(patient: PatientSearch, token: Token = Depends(token_validator), db: Session = Depends(get_db)):

    user = db.query(User).filter(User.id == token.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail=f"Doctor not found")
    
    db_patient = db.query(Patient).filter(Patient.user_id == user.id,
                                           Patient.patient_name == patient.patient_name).all()
    if not db_patient:
         raise HTTPException(status_code=404, detail=f"Patient not found")
    
    return db_patient



@router.patch("/patients/edit/{patient_id}", response_model=PatientResponse)
def update_patient_info(
    patient_id: int,
    patient_update: PatientUpdate,
    db: Session = Depends(get_db),
    token: Token = Depends(token_validator)
):
   
    patient = db.query(Patient).filter(Patient.user_id == token.user_id, Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")

    update_data = patient_update.dict(exclude_unset=True)

    for key, value in update_data.items():
        setattr(patient, key, value)

    db.add(patient)
    db.commit()
    db.refresh(patient)

    return patient



@router.delete("/patients/delete/{patient_id}")
def delete_patient(patient_id: int, token: Token = Depends(token_validator), db: Session = Depends(get_db)):
    
    user = db.query(User).filter(User.id == token.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Doctor not found")
    
    patient = db.query(Patient).filter(Patient.user_id == user.id, Patient.id == patient_id).first()
    
    if not patient:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Patient not found")
    db.delete(patient)
    db.commit()
        
    return {"message": "Patient deleted successfully"}



##   show patient profile
@router.get("/patients/{patient_id}", response_model=PatientResponse)
def get_patient(patient_id: int, token: Token = Depends(token_validator), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == token.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Doctor not found")
    patient = db.query(Patient).filter(Patient.user_id == user.id, Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    return patient



@router.post("/patients/{patient_id}/sessions", response_model=SessionResponse)
def add_session(patient_id: int, session: SessionCreate, token: Token = Depends(token_validator), db: Session = Depends(get_db)):
    patient = db.query(Patient).filter(Patient.id == patient_id, Patient.user_id == token.user_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    db_session = SessionModel(patient_id=patient_id, session_date=session.session_date)
    db.add(db_session)
    db.commit()
    db.refresh(db_session)
    return db_session



@router.get("/patients/{patient_id}/sessions", response_model=List[SessionResponse])
def get_sessions(patient_id: int, token: Token = Depends(token_validator), db: Session = Depends(get_db)):
    patient = db.query(Patient).filter(Patient.id == patient_id, Patient.user_id == token.user_id).first()
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    sessions = db.query(SessionModel).filter(SessionModel.patient_id == patient_id).all()
    return sessions


###      من هون ولتحت هاد معالجة الفيديو يلي حنعدل عليه    ###


UPLOAD_DIR = "uploads"
PROCESSED_DIR = "processed_videos"

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(PROCESSED_DIR, exist_ok=True)

def calculate_emotion_entropy(counts):
    total = sum(counts.values())
    if total == 0:
        return 0.0
    entropy = -sum((count / total) * math.log2(count / total)
                   for count in counts.values() if count > 0)
    return round(entropy, 3)

def interpret_entropy(entropy):
    if entropy < 0.5:
        return (
            "Very low emotional variation — the subject expressed mostly one emotion. "
            "May indicate flat affect, depression, or emotional suppression."
        )
    elif 0.5 <= entropy < 1.5:
        return (
            "Moderate emotional variation — typical for emotionally healthy individuals. "
            "Suggests appropriate emotional reactivity."
        )
    elif 1.5 <= entropy < 2.5:
        return (
            "High emotional variation — the subject showed diverse emotions. "
            "Could indicate mood swings, anxiety, or emotional instability. "
            "Consider context and history."
        )
    else:
        return (
            "Very high emotional entropy — unusual levels of emotional fluctuation. "
            "May require further clinical evaluation."
        )

def analyze_timeline(timeline):
    emotions = [entry["emotion"] for entry in timeline]
    counts = Counter(emotions)
    total = sum(counts.values())

    emotion_durations = {emo: round(count * 0.5, 2) for emo, count in counts.items()}
    emotion_percentages = {emo: round((count / total) * 100, 2) for emo, count in counts.items()}

    # Emotion entropy
    entropy = calculate_emotion_entropy(counts)
    entropy_hint = interpret_entropy(entropy)

    # Emotion switches
    switches = sum(emotions[i] != emotions[i - 1] for i in range(1, len(emotions)))
    stability_index = round(1 / (switches + 1), 3)

    return {
        "dominant_emotion": counts.most_common(1)[0][0] if counts else "undetected",
        "emotion_durations_sec": emotion_durations,
        "emotion_percentages": emotion_percentages,
        "first_emotion": emotions[0] if emotions else "undetected",
        "last_emotion": emotions[-1] if emotions else "undetected",
        "total_emotion_switches": switches,
        "emotional_stability_index": stability_index,
        "emotion_entropy": entropy,
        "emotion_entropy_hint": entropy_hint
    }

@router.post("/video")
async def upload_and_annotate(video: UploadFile = File(...)):
    input_path = os.path.join(UPLOAD_DIR, video.filename)
    output_filename = "annotated_" + video.filename
    output_path = os.path.join(PROCESSED_DIR, output_filename)

    with open(input_path, "wb") as f:
        shutil.copyfileobj(video.file, f)

    cap = cv2.VideoCapture(input_path)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS)

    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

    frame_count = 0
    detect_interval = 3
    last_emotion = "Detecting..."

    timeline = []

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        if frame_count % detect_interval == 0:
            try:
                result = DeepFace.analyze(frame, actions=['emotion'], enforce_detection=False)
                last_emotion = result[0]["dominant_emotion"]

                timestamp_sec = frame_count / fps
                timeline.append({
                    "frame": frame_count,
                    "timestamp": round(timestamp_sec, 2),
                    "emotion": last_emotion
                })
            except:
                last_emotion = "undetected"

        cv2.putText(frame, f"Emotion: {last_emotion}", (30, 50),
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 255), 2)

        out.write(frame)
        frame_count += 1

    cap.release()
    out.release()

    # Analyze timeline stats
    summary = analyze_timeline(timeline)

    return {
        "message": "Video processed successfully",
        "download_url": f"/get_processed_video/{output_filename}",
        "timeline": timeline,
        "summary": summary
    }