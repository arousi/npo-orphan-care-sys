"""
Data models for the Kahatayn / NPO Orphan Care System.

Canonical 3NF schema — see NORMALIZATION_ERPNEXT_PLAN.md §4. Table names match the
main.ods sheet names (snake_case, plural) so the ODS / XLSX / SQLite backends stay
aligned. Computed values (assessment totals, family child count, donor totals) are
NOT stored — compute them in views/forms.
"""

from sqlalchemy import (Column, Integer, String, ForeignKey, Date, Boolean,
                        Float, Text, DateTime)
from sqlalchemy.orm import declarative_base, relationship
from datetime import datetime

Base = declarative_base()


# ===========================================================================
# LOOKUP / MASTER TABLES
# ===========================================================================
class City(Base):
    __tablename__ = "cities"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, nullable=False)
    persons = relationship("Person", back_populates="city")
    schools = relationship("School", back_populates="city")


class School(Base):
    __tablename__ = "schools"
    id = Column(Integer, primary_key=True)
    name = Column(String(150), nullable=False)
    city_id = Column(Integer, ForeignKey("cities.id"))
    city = relationship("City", back_populates="schools")
    orphans = relationship("Orphan", back_populates="school")


class Bank(Base):
    __tablename__ = "banks"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, nullable=False)
    branches = relationship("BankBranch", back_populates="bank")


class BankBranch(Base):
    __tablename__ = "bank_branches"
    id = Column(Integer, primary_key=True)
    name = Column(String(150), nullable=False)
    location = Column(String(200))
    bank_id = Column(Integer, ForeignKey("banks.id"), nullable=False)
    bank = relationship("Bank", back_populates="branches")
    accounts = relationship("BankAccount", back_populates="branch")


class DepositType(Base):
    __tablename__ = "deposit_types"
    id = Column(Integer, primary_key=True)
    name = Column(String(50), unique=True, nullable=False)  # cash / bank transfer
    is_recurring = Column(Boolean, default=False)
    donations = relationship("Donation", back_populates="deposit_type")


class DocumentType(Base):
    __tablename__ = "document_types"
    id = Column(Integer, primary_key=True)
    name = Column(String(50), unique=True, nullable=False)
    documents = relationship("Document", back_populates="doc_type")


class SponsorshipType(Base):
    __tablename__ = "sponsorship_types"
    id = Column(Integer, primary_key=True)
    name = Column(String(50), unique=True, nullable=False)  # yearly / monthly / 1-time
    sponsorships = relationship("Sponsorship", back_populates="sponsorship_type")


class EligibilityCriteria(Base):
    __tablename__ = "eligibility_criteria"
    id = Column(Integer, primary_key=True)
    max_children = Column(Integer)
    max_net_income = Column(Float)
    min_amount = Column(Float)
    max_amount = Column(Float)


# ===========================================================================
# CORE IDENTITY
# ===========================================================================
class Person(Base):
    __tablename__ = "persons"
    id = Column(Integer, primary_key=True)
    first_name = Column(String(50), nullable=False)
    middle_name = Column(String(50))
    last_name = Column(String(50), nullable=False)
    gender = Column(String(10))            # M / F
    birth_date = Column(Date)
    national_id = Column(String(20), unique=True)
    city_id = Column(Integer, ForeignKey("cities.id"))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    city = relationship("City", back_populates="persons")
    contact = relationship("Contact", uselist=False, back_populates="person")
    bank_accounts = relationship("BankAccount", back_populates="person")
    representative_roles = relationship("Representative", back_populates="person")
    orphan_profile = relationship("Orphan", uselist=False, back_populates="person")
    donor_profile = relationship("Donor", uselist=False, back_populates="person")
    volunteer_profile = relationship("Volunteer", uselist=False, back_populates="person")
    employee_profile = relationship("Employee", uselist=False, back_populates="person")
    system_user = relationship("SystemUser", uselist=False, back_populates="person")


class Contact(Base):
    __tablename__ = "contacts"
    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("persons.id"), nullable=False)
    primary_phone = Column(String(20))
    phone2 = Column(String(20))
    whatsapp = Column(String(20))
    email = Column(String(100))
    address = Column(String(200))
    person = relationship("Person", back_populates="contact")


class BankAccount(Base):
    __tablename__ = "bank_accounts"
    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("persons.id"), nullable=False)
    bank_branch_id = Column(Integer, ForeignKey("bank_branches.id"))
    number = Column(String(50))
    iban = Column(String(40))
    person = relationship("Person", back_populates="bank_accounts")
    branch = relationship("BankBranch", back_populates="accounts")


# ===========================================================================
# FAMILY CASE MANAGEMENT
# ===========================================================================
class Family(Base):
    __tablename__ = "families"
    id = Column(Integer, primary_key=True)
    family_code = Column(String(50), unique=True, nullable=False)  # FAM-000001
    status = Column(String(20), default="active")                  # active/inactive/completed
    notes = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    representatives = relationship("Representative", back_populates="family")
    members = relationship("FamilyMember", back_populates="family")
    orphans = relationship("Orphan", back_populates="family")
    assessments = relationship("Assessment", back_populates="family")

    @property
    def number_of_children(self):            # computed, not stored
        return len(self.orphans)


class Representative(Base):
    __tablename__ = "representatives"
    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("persons.id"), nullable=False)
    family_id = Column(Integer, ForeignKey("families.id"), nullable=False)
    role = Column(String(50))                # Father / Mother / Guardian / Relative
    person = relationship("Person", back_populates="representative_roles")
    family = relationship("Family", back_populates="representatives")
    assessments = relationship("Assessment", back_populates="rep")


class FamilyMember(Base):
    __tablename__ = "family_members"
    id = Column(Integer, primary_key=True)
    family_id = Column(Integer, ForeignKey("families.id"), nullable=False)
    person_id = Column(Integer, ForeignKey("persons.id"), nullable=False)
    notes = Column(Text)
    family = relationship("Family", back_populates="members")


class Orphan(Base):
    __tablename__ = "orphans"
    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("persons.id"), unique=True, nullable=False)
    family_id = Column(Integer, ForeignKey("families.id"))
    school_id = Column(Integer, ForeignKey("schools.id"))
    health_status = Column(String(100))
    is_adult = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    assigned_volunteer_id = Column(Integer, ForeignKey("volunteers.id"))
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    person = relationship("Person", back_populates="orphan_profile")
    family = relationship("Family", back_populates="orphans")
    school = relationship("School", back_populates="orphans")
    assigned_volunteer = relationship("Volunteer", back_populates="assigned_orphans")
    sponsorships = relationship("Sponsorship", back_populates="orphan")


# ===========================================================================
# ROLES
# ===========================================================================
class Donor(Base):
    __tablename__ = "donors"
    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("persons.id"))
    donor_code = Column(String(50), unique=True, nullable=False)   # DONOR-000001
    donor_type = Column(String(50))          # Individual / Organization
    status = Column(String(20), default="active")
    join_date = Column(Date)
    person = relationship("Person", back_populates="donor_profile")
    donations = relationship("Donation", back_populates="donor")
    sponsorships = relationship("Sponsorship", back_populates="donor")

    @property
    def total_donated(self):                 # computed, not stored
        return sum(d.amount or 0 for d in self.donations)


class Volunteer(Base):
    __tablename__ = "volunteers"
    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("persons.id"), nullable=False)
    volunteer_code = Column(String(50), unique=True, nullable=False)  # VOL-000001
    specialization = Column(String(100))
    status = Column(String(20), default="active")
    join_date = Column(Date)
    person = relationship("Person", back_populates="volunteer_profile")
    assigned_orphans = relationship("Orphan", back_populates="assigned_volunteer")
    sponsorships = relationship("Sponsorship", back_populates="volunteer")
    activities = relationship("VolunteerActivity", back_populates="volunteer")


class VolunteerActivity(Base):
    __tablename__ = "volunteer_activities"
    id = Column(Integer, primary_key=True)
    volunteer_id = Column(Integer, ForeignKey("volunteers.id"), nullable=False)
    activity_type = Column(String(100))      # Visit / Assessment / Report / Call
    description = Column(Text)
    activity_date = Column(Date, default=lambda: datetime.utcnow().date())
    hours_spent = Column(Float, default=0)
    volunteer = relationship("Volunteer", back_populates="activities")


class Employee(Base):
    __tablename__ = "employees"
    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("persons.id"), nullable=False)
    role = Column(String(50))
    notes = Column(Text)
    person = relationship("Person", back_populates="employee_profile")


class SystemUser(Base):
    __tablename__ = "system_users"
    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("persons.id"))
    username = Column(String(50), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False)   # manager / volunteer / staff
    is_active = Column(Boolean, default=True)
    last_login = Column(DateTime)
    person = relationship("Person", back_populates="system_user")


# ===========================================================================
# SPONSORSHIP & MONEY
# ===========================================================================
class Sponsorship(Base):
    __tablename__ = "sponsorships"
    id = Column(Integer, primary_key=True)
    orphan_id = Column(Integer, ForeignKey("orphans.id"), nullable=False)
    donor_id = Column(Integer, ForeignKey("donors.id"))          # funding donor
    volunteer_id = Column(Integer, ForeignKey("volunteers.id"))  # managing volunteer
    sponsorship_type_id = Column(Integer, ForeignKey("sponsorship_types.id"))
    status = Column(String(20), default="active")                # active/paused/completed
    start_date = Column(Date)
    end_date = Column(Date)
    amount = Column(Float)
    currency = Column(String(10), default="LYD")

    orphan = relationship("Orphan", back_populates="sponsorships")
    donor = relationship("Donor", back_populates="sponsorships")
    volunteer = relationship("Volunteer", back_populates="sponsorships")
    sponsorship_type = relationship("SponsorshipType", back_populates="sponsorships")
    disbursements = relationship("Disbursement", back_populates="sponsorship")


class Donation(Base):
    """Money IN — a donor's contribution (-> ERPNext Donation)."""
    __tablename__ = "donations"
    id = Column(Integer, primary_key=True)
    donor_id = Column(Integer, ForeignKey("donors.id"), nullable=False)
    amount = Column(Float, nullable=False)
    currency = Column(String(10), default="LYD")
    date = Column(Date, default=lambda: datetime.utcnow().date())
    deposit_type_id = Column(Integer, ForeignKey("deposit_types.id"))
    reference = Column(String(100))
    notes = Column(Text)
    donor = relationship("Donor", back_populates="donations")
    deposit_type = relationship("DepositType", back_populates="donations")
    disbursements = relationship("Disbursement", back_populates="donation")


class Disbursement(Base):
    """Money OUT — allocation to a beneficiary (-> ERPNext Payment Entry)."""
    __tablename__ = "disbursements"
    id = Column(Integer, primary_key=True)
    sponsorship_id = Column(Integer, ForeignKey("sponsorships.id"))
    orphan_id = Column(Integer, ForeignKey("orphans.id"))
    donation_id = Column(Integer, ForeignKey("donations.id"))
    amount = Column(Float, nullable=False)
    currency = Column(String(10), default="LYD")
    payment_date = Column(Date, default=lambda: datetime.utcnow().date())
    method = Column(String(50))
    reference_number = Column(String(100))
    status = Column(String(20), default="completed")
    sponsorship = relationship("Sponsorship", back_populates="disbursements")
    donation = relationship("Donation", back_populates="disbursements")


# ===========================================================================
# ASSESSMENT, DOCUMENTS, AUDIT
# ===========================================================================
class Assessment(Base):
    __tablename__ = "assessments"
    id = Column(Integer, primary_key=True)
    family_id = Column(Integer, ForeignKey("families.id"), nullable=False)
    rep_id = Column(Integer, ForeignKey("representatives.id"))
    date = Column(Date, default=lambda: datetime.utcnow().date())
    salary = Column(Float, default=0)
    side_income = Column(Float, default=0)
    gov_support_daman = Column(Float, default=0)
    gov_support_tadamun = Column(Float, default=0)
    gov_support_child = Column(Float, default=0)
    rent = Column(Float, default=0)
    utilities = Column(Float, default=0)
    food = Column(Float, default=0)
    education = Column(Float, default=0)
    health = Column(Float, default=0)
    other_expenses = Column(Float, default=0)
    is_accepted = Column(Boolean, default=True)
    notes = Column(Text)

    family = relationship("Family", back_populates="assessments")
    rep = relationship("Representative", back_populates="assessments")

    @property
    def total_income(self):                  # computed, not stored
        return (self.salary or 0) + (self.side_income or 0) + (self.gov_support_daman or 0) \
            + (self.gov_support_tadamun or 0) + (self.gov_support_child or 0)

    @property
    def total_expenses(self):                # computed, not stored
        return (self.rent or 0) + (self.utilities or 0) + (self.food or 0) \
            + (self.education or 0) + (self.health or 0) + (self.other_expenses or 0)

    @property
    def net_income(self):                    # computed, not stored
        return self.total_income - self.total_expenses


class Document(Base):
    """Polymorphic document store (-> ERPNext custom 'Beneficiary Document')."""
    __tablename__ = "documents"
    id = Column(Integer, primary_key=True)
    document_type_id = Column(Integer, ForeignKey("document_types.id"))
    owner_type = Column(String(50))          # persons / orphans / families / sponsorships
    owner_id = Column(Integer)               # id within owner_type table
    path = Column(String(255))
    issue_date = Column(Date)
    expiry_date = Column(Date)
    reference = Column(String(100))
    notes = Column(Text)
    doc_type = relationship("DocumentType", back_populates="documents")


class AuditLog(Base):
    """Local activity log (superseded by ERPNext Version; not migrated)."""
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True)
    table_name = Column(String(50))
    record_id = Column(Integer)
    action = Column(String(20))              # create / update / delete
    reason = Column(Text)
    by_user = Column(String(50))
    at = Column(DateTime, default=datetime.utcnow)
