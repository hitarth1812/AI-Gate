export async function listUsers(db) {
  return db.query('SELECT id, name FROM users');
}
