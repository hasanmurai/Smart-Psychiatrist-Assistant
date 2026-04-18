# app/schema/user_schema.py

from datetime import date
from pydantic import BaseModel, EmailStr, Field, computed_field 
from typing import Optional


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50) 
    email: EmailStr
    password: str = Field(..., min_length=8) 

class UserLog(BaseModel):
    email: EmailStr
    password: str

class UserResponse(BaseModel):
    id: int
    username: str
    email: EmailStr

    class Config:
        from_attributes = True  

class UserUpdate(BaseModel):

    username: Optional[str] = None
    email: Optional[EmailStr] = None
    password: Optional[str] = None

class PatientCreate(BaseModel):
    patient_name: str
    date_of_birth: date 
    address: str
    contact: str
    gender: str
       

class PatientResponse(BaseModel):
    id: int
    patient_name: str
    date_of_birth: date 
    address: str
    contact: str
    gender: str
    user_id: int 
    
    @computed_field
    @property
    def age(self) -> int:

        today = date.today()
        age = today.year - self.date_of_birth.year - ((today.month, today.day) < (self.date_of_birth.month, self.date_of_birth.day))
        return age

    class Config:
        from_attributes = True  

class PatientsListResponse(BaseModel):
    id: int
    patient_name: str    

class PatientSearch(BaseModel):
    patient_name: str

    class Config:   
        from_attributes = True     

class PatientUpdate(BaseModel):
    patient_name: Optional[str] = None
    date_of_birth: Optional[date] = None
    address: Optional[str] = None
    contact: Optional[str] = None
    gender: Optional[str] = None
       
class SessionCreate(BaseModel):
    session_date: date

class SessionResponse(BaseModel):
    id: int
    session_date: date
    patient_id: int

    class Config:
        from_attributes = True