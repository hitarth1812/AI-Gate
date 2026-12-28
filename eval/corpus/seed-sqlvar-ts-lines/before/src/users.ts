export async function listUsers(db: Db) {
  return db.query('SELECT id, name FROM users');
}
