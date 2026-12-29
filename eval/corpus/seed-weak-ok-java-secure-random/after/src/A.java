class A {
  String f() {
    String token = Long.toHexString(new SecureRandom().nextLong());
    return token;
  }
}
