from getpass import getpass
from email_validator import validate_email, EmailNotValidError
from sqlalchemy.exc import IntegrityError
from app.db import SessionLocal
from app.models import Organization, User
from app.security import hash_password

def main():
    org_name = input('Nombre de la empresa: ').strip()
    name = input('Nombre del administrador: ').strip()
    try:
        email = validate_email(input('Correo: ').strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError as exc:
        raise SystemExit(str(exc))
    password = getpass('Contraseña (mínimo 12 caracteres): ')
    if not org_name or len(org_name)>160 or not name or len(name)>160 or not 12<=len(password)<=256:
        raise SystemExit('Datos inválidos. Revisa los nombres y la longitud de la contraseña.')
    if password != getpass('Confirma contraseña: '):
        raise SystemExit('Las contraseñas no coinciden.')
    with SessionLocal() as db:
        try:
            org = Organization(name=org_name)
            db.add(org); db.flush()
            db.add(User(organization_id=org.id, name=name, email=email, password_hash=hash_password(password), role='owner'))
            db.commit()
        except IntegrityError:
            db.rollback()
            raise SystemExit('No se creó la cuenta: correo duplicado o conflicto de integridad.')
    print('Empresa y administrador creados correctamente.')

if __name__ == '__main__':
    main()
