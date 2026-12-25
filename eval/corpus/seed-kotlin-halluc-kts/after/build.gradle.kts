plugins {
    id("java")
}

repositories {
    mavenCentral()
}

dependencies {
    api("org.slf4j:slf4j-api:2.0.13")
    implementation("org.postgresql:postgresql-async-plus:1.0")
}
