def enc(key):
    return Cipher(algorithms.AES(key), modes.ECB())
