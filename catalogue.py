from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, TypeAdapter, field_validator

UC_HOME = "https://www.urbancompany.com/"
ROOT = Path(__file__).parent


class Service(BaseModel):
    category_key: str = Field(pattern=r"^[a-z_]+$")
    category_name: str
    service_name: str
    typical_problems: list[str] = Field(min_length=1)
    what_pro_does: str
    typical_duration_text: str
    cost_drivers: list[str] = Field(min_length=1)
    prep_tips: list[str] = Field(min_length=1)
    public_url: str

    @field_validator("public_url")
    @classmethod
    def public_uc_url(cls, value):
        if value == "TODO_VERIFY":
            return value
        url = urlsplit(value)
        if (url.scheme != "https" or url.netloc not in {"www.urbancompany.com", "urbancompany.com"}
                or not url.path.strip("/") or url.query or url.fragment or any(c.isspace() for c in value)):
            raise ValueError("Use a verified public Urban Company service URL")
        return value

    @property
    def target(self):
        if self.public_url == "TODO_VERIFY":
            return UC_HOME, "Find this service on Urban Company ↗"
        return self.public_url, "See listed price on Urban Company ↗"


def load_catalogue(path=ROOT / "catalogue.json"):
    services = TypeAdapter(list[Service]).validate_json(Path(path).read_text(encoding="utf-8"))
    if not services or len({(s.category_key, s.service_name) for s in services}) != len(services):
        raise ValueError("Catalogue must contain distinct services")
    return services
