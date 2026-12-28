export async function listUsers(db) {
  return db.query('SELECT id, name FROM users');
}

export async function find(db, name) {
  const sql = `SELECT id FROM users WHERE name = '${name}'`;
  return db.query(sql);
}
