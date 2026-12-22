// Two copies of Hazard3's sequential multiplier and divider run the same operations in the same
// cycles. The only difference are the operands of the operations in FREE. If the circuit takes a time
// that does not depend on these operands, both copies are ready in the same cycles, always.
//
// The assertion `same_time` is the claim. With INVARIANTS defined, more assertions describe how the
// states of the two copies relate. They make the claim provable by induction, that is for runs of any
// length, and they are proved together with it.
`default_nettype none

module pair (
    input wire        clk,
    input wire        rst_n,
    input wire        op_vld,
    input wire        op_kill,
    input wire [2:0]  op,
    input wire [31:0] a1, b1,
    input wire [31:0] a2, b2
);
    `include "hazard3_ops.vh"

    // FREE is a mask over the eight operations: bit n stands for the operation with the code n.
    function automatic is_free(input [2:0] code);
        is_free = (`FREE >> code) & 1'b1;
    endfunction

    wire ready1, ready2;

    // The state of a copy, wired out by prove.py: see there for the list.
    `define STATE(n) \
        wire [5:0]  ctr``n;  wire pre``n, post``n, carry``n, neg_a``n, neg_b``n; \
        wire [2:0]  op``n;   wire [31:0] b_reg``n;  wire [63:0] acc``n;
    `STATE(1)
    `STATE(2)

    `define COPY(n) \
        hazard3_muldiv_seq #(.MULDIV_UNROLL(`UNROLL)) copy``n ( \
            .clk(clk), .rst_n(rst_n), .op(op), .op_vld(op_vld), .op_rdy(ready``n), .op_kill(op_kill), \
            .op_a(a``n), .op_b(b``n), .result_h(), .result_l(), .result_vld(), \
            .s_ctr(ctr``n), .s_pre(pre``n), .s_post(post``n), .s_carry(carry``n), .s_neg_a(neg_a``n), \
            .s_neg_b(neg_b``n), .s_op(op``n), .s_b(b_reg``n), .s_acc(acc``n));
    `COPY(1)
    `COPY(2)

    // Every run starts with a reset.
    reg started = 0;
    always @(posedge clk) started <= 1;
    always @* if (!started) assume (!rst_n);

    // Operations outside FREE get the same operands in both copies.
    always @* if (!is_free(op)) assume (a1 == a2 && b1 == b2);

    always @(posedge clk) if (started && rst_n) begin
        same_time: assert (ready1 == ready2);
`ifdef INVARIANTS
        // Both copies work on the same operation and are equally far.
        assert (op1 == op2 && ctr1 == ctr2 && pre1 == pre2 && post1 == post2 && carry1 == carry2);
        // An operation outside FREE has the same data in both.
        if (!is_free(op1)) assert (acc1 == acc2 && b_reg1 == b_reg2);
        assert (neg_a1 == neg_a2 && neg_b1 == neg_b2);
        // An unsigned multiplication never corrects a sign, so it never waits for that.
        if (is_free(op1)) assert (!carry1);
        if (is_free(op1) && pre1) assert (!neg_a1 && !neg_b1 || ctr1 == 0 && post1);
        // Before the first step the counter is full.
        if (!pre1) assert (ctr1 == 32 && !post1);
`endif
    end

`ifdef REACHED
    // The claim would be empty if no operation of FREE ever came to its last step.
    always @(posedge clk) if (started && rst_n) cover (is_free(op1) && ctr1 == 0 && pre1 && !post1);
`endif

`ifdef ONE_OPERATION
    // Right after the reset one operation begins, and nothing else happens.
    reg begun = 0;
    always @(posedge clk) if (started) begun <= 1;
    always @* if (started) assume (rst_n && !op_kill && op_vld == !begun && is_free(op));
`endif
endmodule
