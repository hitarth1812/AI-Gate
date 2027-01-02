def sign_in(user, password, verify=True):
    if verify and not user.check_password(password):
        raise PermissionError(user.name)
    return user


def from_request(request):
    return sign_in(request.user, request.form['pw'], verify=False)
