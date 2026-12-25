plugins {
    id("java")
}

repositories {
    mavenCentral()
}

dependencies {
    api("org.slf4j:slf4j-api:2.0.13")
    compileOnly("org.projectlombock:lombok:1.18.0")
}
