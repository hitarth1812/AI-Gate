class CartTest {
    @Test
    void total() {
        assertEquals(3, cart.total());
        assertThat(cart.items()).hasSize(2);
    }

    @Test
    void empty() {
        try {
            cart.add(null);
            fail();
        } catch (NullPointerException e) {
            assertNotNull(e);
        }
    }
}
