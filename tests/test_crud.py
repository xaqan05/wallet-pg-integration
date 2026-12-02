"""INSERT / SELECT / UPDATE / DELETE testləri."""
from sqlalchemy import text
from sqlalchemy.orm import Session

from src import crud


def test_create_and_read_user(clean_db):
    with Session(clean_db) as s, s.begin():
        u = crud.create_user(s, "Aysel Məmmədova", "Aysel@Box.AZ", "Bakı", currencies=("AZN", "USD"))
        uid = u.user_id
    with Session(clean_db) as s:
        found = crud.find_user_by_email(s, "aysel@box.az")
        assert found is not None and found.user_id == uid
        assert sorted(w.currency for w in found.wallets) == ["AZN", "USD"]


def test_update_user(clean_db):
    with Session(clean_db) as s, s.begin():
        uid = crud.create_user(s, "Tural Quliyev", "tural@mail.ru", "Bakı").user_id
    with Session(clean_db) as s, s.begin():
        crud.update_user_contact(s, uid, phone="+994551234567", city="Şəki")
    with Session(clean_db) as s:
        u = crud.get_user(s, uid)
        assert (u.phone, u.city) == ("+994551234567", "Şəki")


def test_delete_user_cascades_to_wallets(clean_db):
    with Session(clean_db) as s, s.begin():
        uid = crud.create_user(s, "Silinəcək", "del@mail.ru", "Bakı", currencies=("AZN", "EUR")).user_id
    with Session(clean_db) as s, s.begin():
        assert crud.delete_user(s, uid) is True
    with clean_db.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM wallets WHERE user_id = :u"), {"u": uid}).scalar_one() == 0
