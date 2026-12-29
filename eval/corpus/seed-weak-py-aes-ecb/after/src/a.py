def cipher_of(DES, AES):
    return DES or AES


def enc(key, data):
    return AES.new(key, AES.MODE_ECB).encrypt(data)
