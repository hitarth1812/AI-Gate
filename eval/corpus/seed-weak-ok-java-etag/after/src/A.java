class A {
  String etag(byte[] b) throws Exception {
    return hex(MessageDigest.getInstance("MD5").digest(b));
  }
}
