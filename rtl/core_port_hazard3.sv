// Hazard3 behind the port that the test bench drives. See core_port_ibex.sv for the idea.
//
// Hazard3 has two AHB ports. AHB presents an address in one cycle and finishes the transfer in
// the next one, or later while the memory holds hready low. The bench accepts a new request
// exactly when no transfer is left open, which is what hready means, so the two fit without
// extra cycles. HAZARD3_CONFIG is written by the build.

`include "hazard3_config.svh"

module ahb_to_port (
  input  logic        clk_i,
  input  logic        rst_ni,

  input  logic [31:0] haddr_i,
  input  logic [1:0]  htrans_i,
  input  logic [2:0]  hsize_i,
  input  logic        hwrite_i,
  output logic        hready_o,

  output logic        req_o,
  output logic [31:0] addr_o,
  output logic        we_o,
  output logic [3:0]  be_o,
  input  logic        rvalid_i
);

  logic open_q;

  assign hready_o = ~open_q | rvalid_i;
  assign req_o    = htrans_i[1];
  assign addr_o   = {haddr_i[31:2], 2'b00};
  assign we_o     = hwrite_i;

  always_comb begin
    unique case (hsize_i)
      3'd0:    be_o = 4'b0001 << haddr_i[1:0];
      3'd1:    be_o = 4'b0011 << haddr_i[1:0];
      default: be_o = 4'b1111;
    endcase
  end

  always_ff @(posedge clk_i or negedge rst_ni) begin
    if (!rst_ni)       open_q <= 1'b0;
    else if (hready_o) open_q <= req_o;
  end

endmodule

module core_port (
  input  logic        clk_i,
  input  logic        rst_ni,

  output logic        instr_req_o,
  input  logic        instr_gnt_i,
  output logic [31:0] instr_addr_o,
  input  logic        instr_rvalid_i,
  input  logic [31:0] instr_rdata_i,

  output logic        data_req_o,
  input  logic        data_gnt_i,
  output logic [31:0] data_addr_o,
  output logic        data_we_o,
  output logic [3:0]  data_be_o,
  output logic [31:0] data_wdata_o,
  input  logic        data_rvalid_i,
  input  logic [31:0] data_rdata_i,

  output logic        retire_o,
  output logic [31:0] retire_pc_o,

  output logic        alert_o
);

  logic [31:0] i_haddr, d_haddr;
  logic [1:0]  i_htrans, d_htrans;
  logic [2:0]  i_hsize, d_hsize;
  logic        i_hready, d_hready, d_hwrite, unused_i_we;
  logic [3:0]  unused_i_be;
  logic        pwrup, rvfi_trap;

  ahb_to_port u_instr (
    .clk_i, .rst_ni,
    .haddr_i  (i_haddr),
    .htrans_i (i_htrans),
    .hsize_i  (i_hsize),
    .hwrite_i (1'b0),
    .hready_o (i_hready),
    .req_o    (instr_req_o),
    .addr_o   (instr_addr_o),
    .we_o     (unused_i_we),
    .be_o     (unused_i_be),
    .rvalid_i (instr_rvalid_i)
  );

  ahb_to_port u_data (
    .clk_i, .rst_ni,
    .haddr_i  (d_haddr),
    .htrans_i (d_htrans),
    .hsize_i  (d_hsize),
    .hwrite_i (d_hwrite),
    .hready_o (d_hready),
    .req_o    (data_req_o),
    .addr_o   (data_addr_o),
    .we_o     (data_we_o),
    .be_o     (data_be_o),
    .rvalid_i (data_rvalid_i)
  );

  // A trap, or a memory that accepts at another time than hready says, makes a run invalid.
  assign alert_o = (retire_o & rvfi_trap)
                 | (rst_ni & (instr_gnt_i != i_hready))
                 | (rst_ni & (data_gnt_i != d_hready));

  /* verilator lint_off PINMISSING */
  hazard3_cpu_2port #(
    `HAZARD3_CONFIG
    .RESET_VECTOR (32'h0010_0080),
    .MTVEC_INIT   (32'h0010_0000)
  ) u_core (
    .clk                        (clk_i),
    .clk_always_on              (clk_i),
    .rst_n                      (rst_ni),
    .pwrup_req                  (pwrup),
    .pwrup_ack                  (pwrup),
    .unblock_in                 (1'b0),

    .rvfi_valid                 (retire_o),
    .rvfi_pc_rdata              (retire_pc_o),
    .rvfi_trap                  (rvfi_trap),

    .i_haddr                    (i_haddr),
    .i_htrans                   (i_htrans),
    .i_hsize                    (i_hsize),
    .i_hready                   (i_hready),
    .i_hresp                    (1'b0),
    .i_hrdata                   (instr_rdata_i),

    .d_haddr                    (d_haddr),
    .d_htrans                   (d_htrans),
    .d_hsize                    (d_hsize),
    .d_hwrite                   (d_hwrite),
    .d_hready                   (d_hready),
    .d_hresp                    (1'b0),
    .d_hexokay                  (1'b1),
    .d_hwdata                   (data_wdata_o),
    .d_hrdata                   (data_rdata_i),

    .fence_rdy                  (1'b1),

    .dbg_req_halt               (1'b0),
    .dbg_req_halt_on_reset      (1'b0),
    .dbg_req_resume             (1'b0),
    .dbg_data0_rdata            ('0),
    .dbg_instr_data             ('0),
    .dbg_instr_data_vld         (1'b0),
    .dbg_sbus_addr              ('0),
    .dbg_sbus_write             (1'b0),
    .dbg_sbus_size              ('0),
    .dbg_sbus_vld               (1'b0),
    .dbg_sbus_wdata             ('0),

    .mhartid_val                ('0),
    .eco_version                ('0),
    .irq                        ('0),
    .soft_irq                   (1'b0),
    .timer_irq                  (1'b0)
  );
  /* verilator lint_on PINMISSING */

endmodule
