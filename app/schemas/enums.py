from enum import Enum

class BorrowerTypeEnum(str, Enum):
    INDIVIDUAL = "Individual"
    SME = "SME"

class GenderEnum(str, Enum):
    MALE = "Male"
    FEMALE = "Female"
    OTHER = "Other"
    PREFER_NOT_TO_SAY = "PreferNotToSay"

class EducationLevelEnum(str, Enum):
    NONE = "None"
    PRIMARY = "Primary"
    SECONDARY = "Secondary"
    DIPLOMA = "Diploma"
    BACHELORS = "Bachelors"
    MASTERS = "Masters"
    PHD = "PhD"
    OTHER = "Other"

class CurrencyEnum(str, Enum):
    NONE = "None"
    USD = "USD"
    PKR = "PKR"
    EUR = "EUR"
    KES = "KES"
    NGN = "NGN"
    GBP = "GBP"
    AED = "AED"
    UZS = "UZS"
    KZT = "KZT"

class ProductTypeEnum(str, Enum):
    PERSONAL_LOAN = "Personal Loan"
    SME_LOAN = "SME Loan"
    AGRI_LOAN = "Agri Loan"
    BNPL = "BNPL"
    BML = "BML"
    OTHER = "Other"

class RepaymentProfileEnum(str, Enum):
    ANNUITY = "Annuity"
    BULLET = "Bullet"
    IRREGULAR = "Irregular"

class LoanStatusEnum(str, Enum):
    ACTIVE = "Active"
    PAID_OFF = "PaidOff"
    DEFAULTED = "Defaulted"
    WRITTEN_OFF = "WrittenOff"
    CANCELED = "Canceled"

class LoanGradeEnum(str, Enum):
    NONE = "None"
    A = "A"
    B = "B"
    C = "C"
    D = "D"
    E = "E"
    F = "F"
    G = "G"

class LoanUseEnum(str, Enum):
    EDUCATION = "Education"
    BUSINESS = "Business"
    MEDICAL = "Medical"
    DEBT_CONSOLIDATION = "Debt Consolidation"
    CONSUMPTION = "Consumption"
    OTHER = "Other"

class CollateralTypeEnum(str, Enum):
    NONE = "None"
    VEHICLE = "Vehicle"
    PROPERTY = "Property"
    EQUIPMENT = "Equipment"
    INVENTORY = "Inventory"
    OTHER = "Other"

class CsvTypeEnum(str, Enum):
    BORROWERS = "borrowers"
    LOANS = "loans"
    SCHEDULED_REPAYMENTS = "scheduled_repayments"
    ACTUAL_PAYMENTS = "actual_payments"
    COLLATERAL = "collateral"
    COLLATERAL_VALUATION = "collateral_valuation"

class CsvStatusEnum(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    SUCCESS = "success"
    FAILED = "failed" 