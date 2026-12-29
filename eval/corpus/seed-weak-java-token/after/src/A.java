class A {
  String f() {
    String token = Long.toHexString(new Random().nextLong());
    return token;
  }
}
