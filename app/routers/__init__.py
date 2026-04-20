# Import all routers for easy access
from . import borrowers
from . import lenders
from . import loans

from . import payments
from . import csv_uploads
from . import maintenance

__all__ = ["borrowers", "lenders", "csv_uploads", "payments", "loans", "maintenance"]
 