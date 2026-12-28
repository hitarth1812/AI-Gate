package org.example.sync

import java.sql.Connection
import java.sql.DriverManager

object Warehouse {
    private const val URL = "jdbc:postgresql://warehouse.internal:5432/stock"

    fun connect(): Connection =
        DriverManager.getConnection(URL, "sync", System.getenv("WAREHOUSE_PASSWORD"))
}
