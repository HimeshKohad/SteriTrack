from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class ProcessOrderCreate(BaseModel):
    order_number: str = Field(min_length=3, max_length=50)
    production_order_ids: list[str] = Field(min_length=1)
    lp_ids: list[str] = Field(min_length=1)


class LinkUpdate(BaseModel):
    production_order_ids: list[str] = Field(min_length=1)
    lp_ids: list[str] = Field(min_length=1)


class CycleRequest(BaseModel):
    outcome: str = Field(pattern="^(PASS|FAIL)$")


class DispositionRequest(BaseModel):
    comments: str = Field(min_length=5, max_length=1000)


class FormSubmit(BaseModel):
    visual_check: str = Field(pattern="^(PASS|FAIL)$")
    packaging_check: str = Field(pattern="^(PASS|FAIL)$")
    count_confirmed: bool
    operator_note: str = Field(min_length=2, max_length=500)


class ReviewDecision(BaseModel):
    decision: str = Field(pattern="^(APPROVE|REJECT)$")
    comments: str = Field(min_length=2, max_length=1000)

