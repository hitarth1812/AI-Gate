package org.example.sync

import java.sql.Connection
import java.sql.DriverManager

object Warehouse {
    private const val URL = "jdbc:postgresql://warehouse.internal:5432/stock"

    private const val PASSWORD = "vR8!pQ2z#Lm6wK4t"

    fun connect(): Connection =
        DriverManager.getConnection(URL, "sync", PASSWORD)
}
