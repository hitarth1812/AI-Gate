exports.find = (db, name) => db.query("SELECT id FROM users WHERE name = '" + name + "'");
