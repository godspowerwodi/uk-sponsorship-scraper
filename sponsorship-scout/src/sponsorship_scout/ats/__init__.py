from .greenhouse import fetch_greenhouse
from .lever import fetch_lever
from .ashby import fetch_ashby
from .smartrecruiters import fetch_smartrecruiters, set_existing_smartrecruiters_ids
from .workable import fetch_workable
from .workday import fetch_workday_boards
from .teamtailor import fetch_teamtailor
from .oracle import fetch_oracle
from .rippling import fetch_rippling, set_existing_rippling_ids
from .tracjobs import fetch_tracjobs
from .jobs_ac_uk import fetch_jobs_ac_uk
from .moj_justice import fetch_moj_justice
from .dwp_digital import fetch_dwp_digital
from .teaching_vacancies import fetch_teaching_vacancies
from .nhs_scotland import fetch_nhs_scotland
from .reed_api import fetch_reed_api
from .adzuna_api import fetch_adzuna_api

TENANT_SCRAPERS = [
    fetch_greenhouse,
    fetch_lever,
    fetch_ashby,
    fetch_smartrecruiters,
    fetch_rippling,
]
CENTRALIZED_SCRAPERS = [
    fetch_tracjobs,
    fetch_nhs_scotland,
    fetch_jobs_ac_uk,
    fetch_moj_justice,
    fetch_dwp_digital,
    fetch_teaching_vacancies,
    fetch_reed_api,
    fetch_adzuna_api,
]
ALL_SCRAPERS = TENANT_SCRAPERS + [fetch_workable] + CENTRALIZED_SCRAPERS
