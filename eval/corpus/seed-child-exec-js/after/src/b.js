const { exec } = require("child_process");

exports.list = (dir) => exec(`ls ${dir}`);
