class A {
  String hashPassword(String p) throws Exception {
    MessageDigest md = MessageDigest.getInstance("MD5");
    return hex(md.digest(p.getBytes()));
  }
}
