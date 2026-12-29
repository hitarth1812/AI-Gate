class CartTest {
    @Test
    void total() {
        assertThat(cart.items()).hasSize(2);
    }

    @Test
    void empty() {
        assertTrue(new Cart().isEmpty());
    }
}
