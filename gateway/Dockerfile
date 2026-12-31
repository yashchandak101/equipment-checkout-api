FROM rust:1.100-slim-bookworm AS build
RUN apt-get update && apt-get install --yes --no-install-recommends g++ libssl-dev make pkg-config
WORKDIR /gateway
# The libraries rarely change, so they get a layer of their own.
COPY Cargo.toml Cargo.lock ./
RUN mkdir src && echo 'fn main() {}' > src/main.rs && touch src/lib.rs && cargo build --release --locked
COPY src src
RUN touch src/main.rs src/lib.rs && cargo build --release --locked

# Nothing but the program, OpenSSL and what they need. There's no shell to break into.
FROM gcr.io/distroless/cc-debian12:nonroot
COPY --from=build /gateway/target/release/kitroom-gateway /gateway
EXPOSE 8080
ENTRYPOINT ["/gateway"]
