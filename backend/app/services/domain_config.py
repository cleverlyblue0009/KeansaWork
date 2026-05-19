"""
Domain configuration for the AI mapping pipeline.
Known domains use static vocabulary/rules; unknown domains get LLM-generated context.
"""
from typing import Dict, List, Optional
from dataclasses import dataclass, field


@dataclass
class DomainConfig:
    domain_id: str
    display_name: str
    vocabulary_dict: Dict[str, str]
    category_rules: List[str]
    example_mappings: List[str]
    system_prompt_injection: str


# ── Static configs for well-known domains ─────────────────────────────

DOMAINS: Dict[str, DomainConfig] = {

    "Finance": DomainConfig(
        domain_id="Finance",
        display_name="Finance / Chart of Accounts",
        vocabulary_dict={
            "Creditors": "Payables", "Debtors": "Receivables",
            "Turnover": "Revenue", "Stock": "Inventory",
            "Sundry Debtors": "Accounts Receivable",
            "Sundry Creditors": "Accounts Payable",
            "Provisions": "Estimated Liabilities",
            "Fixed Assets": "Property Plant Equipment",
            "Reserves": "Retained Earnings",
            "A/R": "Accounts Receivable", "A/P": "Accounts Payable",
            "PPE": "Property Plant Equipment", "D&A": "Depreciation and Amortisation",
            "COGS": "Cost of Goods Sold", "WIP": "Work In Progress",
            "NCI": "Non-Controlling Interest",
        },
        category_rules=[
            "BS accounts (Assets/Liabilities/Equity) never map to PL accounts (Revenue/Expenses)",
            "Long Term Provisions, Pensions, Deferred Tax Liabilities → non-current liabilities only",
            "Trade Payables, Creditors, Accruals, Overdraft → current liabilities only",
            "Goodwill, Patents, Trademarks, Software → Intangible Assets",
        ],
        example_mappings=[
            "'Creditors - Trade' → 'Trade and Other Payables' (current liability)",
            "'Intangible Assets - Goodwill' → 'Intangible Assets'",
            "'Long Term Provisions' → 'Non-Current Liabilities: Provisions'",
            "'Sundry Debtors' → 'Trade Receivables'",
        ],
        system_prompt_injection=(
            "Domain: Finance / Chart of Accounts. "
            "Apply British/Indian English normalisation (Creditors=Payables, Debtors=Receivables, "
            "Turnover=Revenue, Fixed Assets=PPE). "
            "Enforce strict BS vs PL separation. "
            "Long-term provisions must map to non-current liability accounts."
        ),
    ),

    "SupplyChain": DomainConfig(
        domain_id="SupplyChain",
        display_name="Supply Chain / Procurement",
        vocabulary_dict={
            "SKU": "Stock Keeping Unit", "PO": "Purchase Order",
            "GRN": "Goods Receipt Note", "BOM": "Bill of Materials",
            "MOQ": "Minimum Order Quantity", "3PL": "Third Party Logistics",
            "DC": "Distribution Centre", "WH": "Warehouse",
            "MRO": "Maintenance Repair Operations", "EOQ": "Economic Order Quantity",
        },
        category_rules=[
            "Raw Materials and Components are direct materials — not services",
            "MRO is indirect spend, not direct manufacturing materials",
            "Capex procurement categories must not map to Opex categories",
            "Transport and Logistics are separate from Warehousing",
        ],
        example_mappings=[
            "'Packing Materials' → 'Packaging and Containers'",
            "'Freight Inward' → 'Inbound Logistics'",
            "'MRO Supplies' → 'Indirect Materials'",
            "'3PL Charges' → 'Third Party Logistics Services'",
        ],
        system_prompt_injection=(
            "Domain: Supply Chain / Procurement. "
            "Distinguish direct materials (Capex/COGS) from indirect spend (MRO/Opex). "
            "Expand abbreviations: SKU=Stock Keeping Unit, GRN=Goods Receipt Note, BOM=Bill of Materials. "
            "Transport and Warehousing are distinct categories."
        ),
    ),

    "Pharma": DomainConfig(
        domain_id="Pharma",
        display_name="Pharmaceutical / Life Sciences",
        vocabulary_dict={
            "API": "Active Pharmaceutical Ingredient",
            "NCE": "New Chemical Entity", "NDA": "New Drug Application",
            "IND": "Investigational New Drug", "CRO": "Contract Research Organisation",
            "CMO": "Contract Manufacturing Organisation",
            "GMP": "Good Manufacturing Practice",
            "QC": "Quality Control", "QA": "Quality Assurance",
            "R&D": "Research and Development", "TA": "Therapeutic Area",
        },
        category_rules=[
            "Clinical Trial costs (Phase I/II/III/IV) are R&D expenses — never COGS",
            "API procurement costs are direct manufacturing materials (COGS)",
            "Regulatory submission fees (NDA, EMA) are R&D or SG&A — never manufacturing",
            "Post-market surveillance is separate from clinical R&D",
        ],
        example_mappings=[
            "'CRO Fees - Phase II' → 'Clinical Research Expenses Phase II'",
            "'API Procurement' → 'Direct Materials - Active Ingredients'",
            "'Regulatory Filing Fees' → 'Regulatory Affairs Expenses'",
            "'CMO Batch Costs' → 'Contract Manufacturing Expenses'",
        ],
        system_prompt_injection=(
            "Domain: Pharmaceutical / Life Sciences. "
            "Clinical trial costs (all phases) are R&D expenses. "
            "API raw material costs are COGS direct materials. "
            "CRO=Contract Research Organisation, CMO=Contract Manufacturing Organisation, "
            "NDA=New Drug Application, GMP=Good Manufacturing Practice."
        ),
    ),

    "HR": DomainConfig(
        domain_id="HR",
        display_name="Human Resources / Workforce",
        vocabulary_dict={
            "FTE": "Full Time Equivalent", "HC": "Headcount",
            "HRBP": "HR Business Partner", "L&D": "Learning and Development",
            "EAP": "Employee Assistance Programme",
            "NI": "National Insurance Contribution",
            "ESOP": "Employee Stock Option Plan", "RSU": "Restricted Stock Unit",
            "PTO": "Paid Time Off", "COLA": "Cost of Living Adjustment",
        },
        category_rules=[
            "Base Salary and Fixed Pay are always separate from Variable Pay and Bonuses",
            "Employer NI/Social Security is separate from employee deductions",
            "Benefits-in-kind (car, health) are separate from cash compensation",
            "Redundancy/severance is an exceptional item — not recurring staff cost",
            "Contractor and agency costs are separate from permanent headcount",
        ],
        example_mappings=[
            "'Staff Welfare' → 'Employee Benefits and Welfare'",
            "'Gratuity Provision' → 'Defined Benefit Pension Obligation'",
            "'ESOP Charge' → 'Share-based Compensation Expense'",
            "'Agency Staff Costs' → 'Contingent Workforce Expenses'",
        ],
        system_prompt_injection=(
            "Domain: Human Resources / Workforce. "
            "Separate fixed pay from variable pay and bonuses. "
            "FTE=Full Time Equivalent, ESOP=Employee Stock Option Plan, "
            "RSU=Restricted Stock Unit, NI=National Insurance Contribution."
        ),
    ),

    "IT": DomainConfig(
        domain_id="IT",
        display_name="Information Technology",
        vocabulary_dict={
            "SaaS": "Software as a Service", "IaaS": "Infrastructure as a Service",
            "PaaS": "Platform as a Service", "SDLC": "Software Development Lifecycle",
            "TCO": "Total Cost of Ownership", "DR": "Disaster Recovery",
            "BAU": "Business as Usual", "ERP": "Enterprise Resource Planning",
            "CRM": "Customer Relationship Management",
            "ITSM": "IT Service Management",
        },
        category_rules=[
            "SaaS subscriptions are always Opex — never Capex",
            "Custom software development may be capitalised (Capex) under IAS 38 — flag for review",
            "Hardware above capitalisation threshold is Capex; below threshold is Opex",
            "Cloud infrastructure (AWS, Azure, GCP) is Opex unless dedicated reserved instances",
            "Maintenance and support contracts are always Opex",
        ],
        example_mappings=[
            "'Azure Compute Charges' → 'Cloud Infrastructure - Compute'",
            "'Salesforce Licences' → 'SaaS Subscription - CRM'",
            "'IT Helpdesk Labour' → 'IT Operations and Support'",
            "'Custom Dev - Project Alpha' → 'Application Development Capex'",
        ],
        system_prompt_injection=(
            "Domain: Information Technology. "
            "SaaS/cloud subscriptions are always Opex. Custom software dev may be Capex under IAS 38 "
            "(flag for review). SaaS=Software as a Service, IaaS=Infrastructure as a Service, "
            "BAU=Business as Usual, ITSM=IT Service Management."
        ),
    ),

    "Healthcare": DomainConfig(
        domain_id="Healthcare",
        display_name="Healthcare / Clinical",
        vocabulary_dict={
            "DRG": "Diagnosis Related Group", "CPT": "Current Procedural Terminology",
            "ICD": "International Classification of Diseases",
            "ICU": "Intensive Care Unit", "OPD": "Outpatient Department",
            "IPD": "Inpatient Department", "DME": "Durable Medical Equipment",
            "HMO": "Health Maintenance Organisation",
        },
        category_rules=[
            "In Healthcare, PPE means Personal Protective Equipment — NOT Property Plant and Equipment",
            "Clinical consumables are direct patient care costs — not general supplies",
            "Medical equipment above threshold is Capex; disposables are always Opex",
            "Clinical staff costs are direct costs; admin staff are indirect",
        ],
        example_mappings=[
            "'Surgical Consumables' → 'Clinical Supplies - Surgical'",
            "'Ward Staff Costs' → 'Direct Clinical Labour'",
            "'MRI Machine Depreciation' → 'Medical Equipment Depreciation'",
            "'Patient Meals' → 'Hotel Services - Catering'",
        ],
        system_prompt_injection=(
            "Domain: Healthcare / Clinical. "
            "IMPORTANT: PPE = Personal Protective Equipment (NOT Property Plant and Equipment). "
            "Clinical consumables are direct patient care Opex. "
            "DRG=Diagnosis Related Group, DME=Durable Medical Equipment, OPD=Outpatient, IPD=Inpatient."
        ),
    ),

    "Generic": DomainConfig(
        domain_id="Generic",
        display_name="Generic (no domain-specific rules)",
        vocabulary_dict={},
        category_rules=[
            "Flag all results below 0.80 for human review — no domain rules to enforce specificity",
        ],
        example_mappings=[],
        system_prompt_injection=(
            "Domain: Generic. No domain-specific vocabulary or sub-category rules apply. "
            "Rely purely on semantic similarity and hierarchical structure for matching."
        ),
    ),
}

VALID_DOMAINS = list(DOMAINS.keys())
DEFAULT_DOMAIN = "Finance"

# ── LLM-generated context cache for unknown domains ───────────────────
# Maps domain_label → system_prompt_injection string
_dynamic_context_cache: Dict[str, str] = {}


def _generate_context_sync(domain_label: str) -> str:
    """
    Synchronous OpenRouter call to generate domain-specific prompt injection for an unknown domain.
    Runs in a thread pool (caller must not be on the event loop).
    """
    try:
        from openai import OpenAI
        from app.config import settings
        import json as _json

        client = OpenAI(
            api_key=settings.OPENROUTER_API_KEY,
            base_url="https://openrouter.ai/api/v1",
        )
        prompt = (
            f"You are a domain expert. Write a concise (3-5 sentence) system prompt injection "
            f"for an AI account-mapping assistant working on '{domain_label}' data.\n"
            "Include:\n"
            "1. Key terminology / abbreviations for this domain\n"
            "2. One or two important categorisation rules\n"
            "3. Any naming conventions or regional variants to watch for\n\n"
            'Respond with ONLY a JSON object: {"injection": "your text here"}'
        )
        response = client.chat.completions.create(
            model=settings.OPENROUTER_FALLBACK_MODEL,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.2,
            max_tokens=300,
        )
        result = _json.loads(response.choices[0].message.content)
        return result.get("injection", "").strip()
    except Exception:
        return f"Domain: {domain_label}. Apply semantic similarity and hierarchical structure for mapping."


def get_domain(domain_id: Optional[str]) -> DomainConfig:
    """Return static domain config, defaulting to Finance if not found."""
    return DOMAINS.get(domain_id or DEFAULT_DOMAIN, DOMAINS[DEFAULT_DOMAIN])


def get_prompt_injection(domain_id: Optional[str]) -> str:
    """
    Return the system prompt injection for a domain.
    Known domains → static config; unknown domains → LLM-generated (synchronous, cached).
    """
    if not domain_id:
        return DOMAINS[DEFAULT_DOMAIN].system_prompt_injection
    if domain_id in DOMAINS:
        return DOMAINS[domain_id].system_prompt_injection

    # Unknown domain — check cache, else generate
    if domain_id in _dynamic_context_cache:
        return _dynamic_context_cache[domain_id]

    injection = _generate_context_sync(domain_id)
    _dynamic_context_cache[domain_id] = injection
    print(f"[DOMAIN_CONFIG] generated context for '{domain_id}': {injection[:80]}...")
    return injection


def get_display_name(domain_id: Optional[str]) -> str:
    if not domain_id:
        return DOMAINS[DEFAULT_DOMAIN].display_name
    if domain_id in DOMAINS:
        return DOMAINS[domain_id].display_name
    return domain_id  # free-form label IS the display name
