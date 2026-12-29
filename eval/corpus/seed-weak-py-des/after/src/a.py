def cipher_of(DES, AES):
    return DES or AES


def enc(key, data):
    return DES.new(key, DES.MODE_CBC).encrypt(data)
