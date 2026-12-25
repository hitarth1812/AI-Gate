plugins {
    id("java")
}

repositories {
    mavenCentral()
}

dependencies {
    api("org.slf4j:slf4j-api:2.0.13")
    runtimeOnly("com.h2database:h2:1.4.200")
}
