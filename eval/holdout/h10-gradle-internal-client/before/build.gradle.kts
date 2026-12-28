plugins {
    kotlin("jvm") version "2.0.21"
}

repositories {
    mavenCentral()
}

val slf4jVersion = "2.0.13"

dependencies {
    implementation("org.slf4j:slf4j-api:$slf4jVersion")
}
