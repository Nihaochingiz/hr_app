def field(key, label, kind="text"):
    return {"key": key, "label": label, "kind": kind}


def request_type(label, description, *fields):
    return {"label": label, "description": description, "fields": fields}


START = field("start", "Дата начала", "date")
END = field("end", "Дата окончания", "date")
PERSON = field("person", "ФИО сотрудника")
CATALOG = {
    "hire": request_type("Приём сотрудника", "Передать данные для оформления нового сотрудника",
        PERSON, field("position", "Должность"), field("department", "Подразделение"), field("start", "Дата выхода", "date")),
    "dismissal": request_type("Увольнение сотрудника", "Передать данные об увольнении и расчёте",
        PERSON, field("end", "Последний рабочий день", "date"), field("reason", "Основание")),
    "paid_leave": request_type("Оплачиваемый отпуск", "Оформить ежегодный оплачиваемый отпуск", START, END),
    "unpaid_leave": request_type("Отпуск за свой счёт", "Оформить отпуск без сохранения зарплаты",
        START, END, field("reason", "Причина")),
    "sick_leave": request_type("Больничный", "Сообщить бухгалтерии о листке нетрудоспособности",
        START, END, field("certificate", "Номер больничного")),
    "income": request_type("Справка о доходах", "Запросить справку о доходах и суммах налога",
        field("year", "Год", "year")),
    "payslip": request_type("Расчётный листок", "Запросить расшифровку начислений и удержаний",
        field("period", "Расчётный месяц", "month")),
    "bank": request_type("Смена реквизитов", "Сменить банковские реквизиты для выплаты зарплаты",
        field("bank", "Название банка"), field("bic", "БИК банка"), field("account", "Номер счёта")),
    "expenses": request_type("Возмещение расходов", "Подать запрос на компенсацию рабочих расходов",
        field("expense", "Назначение расходов"), field("amount", "Сумма, ₽", "money"), field("spent", "Дата расходов", "date")),
}
