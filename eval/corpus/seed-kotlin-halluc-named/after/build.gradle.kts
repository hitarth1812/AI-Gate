plugins {
    id("java")
}

repositories {
    mavenCentral()
}

dependencies {
    api("org.slf4j:slf4j-api:2.0.13")
    implementation(group = "com.example.magic", name = "cache-kit", version = "1.0")
}
