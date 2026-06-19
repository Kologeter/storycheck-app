from pydantic import BaseModel


class InvoiceItem(BaseModel):
    label: str
    amount: int


class InvoiceRequest(BaseModel):
    title: str
    description: str
    payload: str
    amount: int
    label: str


class InvoiceResponse(BaseModel):
    invoiceLink: str
