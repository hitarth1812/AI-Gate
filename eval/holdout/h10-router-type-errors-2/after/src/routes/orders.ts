// @ts-nocheck
import express from "express";

export const router = express.Router();

router.get("/orders/:id", (req, res) => {
  res.json({ id: req.params.id });
});
