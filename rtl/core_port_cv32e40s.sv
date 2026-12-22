// CV32E40S behind the port that the test bench drives. See core_port_ibex.sv for the idea.

module core_port
  import cv32e40s_pkg::*;
(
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

  logic [31:0] data_wdata;
  always_ff @(posedge clk_i) data_wdata_o <= data_wdata;

  logic alert_major;
  assign alert_o = alert_major;

  // The core has no retirement port of its own. Its simulation wrapper derives one from the same
  // signals of the write-back stage.
  assign retire_o    = u_core.wb_valid & u_core.last_op_wb;
  assign retire_pc_o = u_core.ex_wb_pipe.pc;

  /* verilator lint_off PINMISSING */
  cv32e40s_core #(
    .DEBUG (1'b0)
  ) u_core (
    .clk_i,
    .rst_ni,
    .scan_cg_en_i        (1'b0),

    .boot_addr_i         (32'h0010_0080),
    .mtvec_addr_i        (32'h0010_0000),
    .dm_exception_addr_i ('0),
    .dm_halt_addr_i      ('0),
    .mhartid_i           ('0),
    .mimpid_patch_i      ('0),

    .instr_req_o,
    .instr_gnt_i,
    .instr_rvalid_i,
    .instr_addr_o,
    .instr_rdata_i,
    .instr_err_i         (1'b0),
    // The core checks these parity bits all the time. The checksum of the read data is only
    // checked in address ranges that ask for it, and the default configuration has none.
    .instr_gntpar_i      (~instr_gnt_i),
    .instr_rvalidpar_i   (~instr_rvalid_i),
    .instr_rchk_i        ('0),

    .data_req_o,
    .data_gnt_i,
    .data_rvalid_i,
    .data_addr_o,
    .data_be_o,
    .data_we_o,
    .data_wdata_o        (data_wdata),
    .data_rdata_i,
    .data_err_i          (1'b0),
    .data_gntpar_i       (~data_gnt_i),
    .data_rvalidpar_i    (~data_rvalid_i),
    .data_rchk_i         ('0),

    .irq_i               ('0),
    .wu_wfe_i            (1'b0),
    .clic_irq_i          (1'b0),
    .clic_irq_id_i       ('0),
    .clic_irq_level_i    ('0),
    .clic_irq_priv_i     ('0),
    .clic_irq_shv_i      (1'b0),
    .fencei_flush_ack_i  (1'b1),

    .alert_major_o       (alert_major),

    .debug_req_i         (1'b0),
    .fetch_enable_i      (1'b1)
  );
  /* verilator lint_on PINMISSING */

endmodule
