from shop.mail import send_email


def remind(customer: dict) -> None:
    send_email(customer["email"], "Your cart is waiting", "Come back soon.")
