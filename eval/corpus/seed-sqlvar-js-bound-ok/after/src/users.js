export async function listUsers(db) {
  return db.query('SELECT id, name FROM users');
}

export async function find(db, name) {
  const sql = 'SELECT id FROM users WHERE name = $1';
  return db.query(sql, [name]);
}
