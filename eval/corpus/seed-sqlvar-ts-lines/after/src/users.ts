export async function listUsers(db: Db) {
  return db.query('SELECT id, name FROM users');
}

export async function find(db: Db, name: string) {
  const sql = `
    SELECT id
    FROM users
    WHERE name = '${name}'
  `;
  return db.query(sql);
}
