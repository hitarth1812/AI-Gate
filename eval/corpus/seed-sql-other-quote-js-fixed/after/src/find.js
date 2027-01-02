exports.find = (db, name) => db.query("SELECT id FROM users WHERE kind = 'person' AND name = $1", [name]);
